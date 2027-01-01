"""Drive one cancellable turn and durably record its public facts."""
import os
import select
import shutil
import signal
import sys
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from subprocess import TimeoutExpired

from . import assistant_mode, procs
from .model_catalog import family as model_family
from .runtimes.base import (RUNTIME_ERROR_CODES, Final, Native, Text, Thinking, ToolCall, ToolResult,
                            TurnContext)
from .store import Store, open_turn, tool_label, utf16_length

STDERR_KEPT_CHARS = 65536
SESSION_KEYS = {"claude-code-local": "session_id", "codex-local": "thread_id"}


def _valid_session(native, runtime):
    key = SESSION_KEYS[runtime]
    value = native.get(key)
    return (set(native) == {key} and isinstance(value, str) and bool(value) and not value.startswith("-")
            and not any(char.isspace() for char in value))


# The reason shown for a turn that did not complete: by error code for a failed turn, by status
# for an interrupted one. It is saved in the ``end`` record and sent with the final event.
# Only a server stop interrupts a turn.
REASONS = {
    "runtime_not_installed": "runtime not installed",
    "runtime_not_logged_in": "login required",
    "model_or_effort_rejected": "model or effort rejected",
    "effort_unsupported": "model or effort rejected",
    "runtime_failed": "runtime failed",
    "session_unavailable": "runtime session unavailable",
    "interrupted": "server stopped",
}


class NativeHistoryUnavailable(Exception):
    """The runtime's own session of this conversation is missing or not the saved one."""


class Busy(Exception):
    """The conversation already has a turn in progress."""


def summary(events: list) -> list:
    """What a client joining after ``events`` needs: the start, the text as one event, the thinking and the calls.

    Every ``call_started`` and ``call_ended`` is repeated in order, and among them each block of thinking as one
    event; ``at`` places them in the text.
    """
    started, text, shown, blocks = events[0], "", [], {}
    for name, data in events[1:]:
        if name == "text":
            text += data["text"]
        elif name in ("call_started", "call_ended"):
            shown.append((name, data))
        else:
            if data["index"] not in blocks:
                blocks[data["index"]] = {**data, "text": []}
                shown.append((name, blocks[data["index"]]))
            blocks[data["index"]]["text"].append(data["text"])
    for block in blocks.values():
        block["text"] = "".join(block["text"])
    joined = [("text", {"turn": started[1]["turn"], "text": text})] if text else []
    return [started, *joined, *shown]


class Events:
    """A running turn's events in order. Any number of clients read them, each from its own position."""

    def __init__(self):
        self._events: list = []
        self._ended = False
        self._changed = threading.Condition()

    def put(self, *events) -> None:
        with self._changed:
            self._events.extend(events)
            self._changed.notify_all()

    def end(self, *final) -> None:
        """Add the final event, if there is one, and close in the same step."""
        with self._changed:
            self._ended = True
            self.put(*final)

    def join(self) -> tuple[list, int] | None:
        """The summary so far and the position right after it; None once the turn has ended."""
        with self._changed:
            return None if self._ended else (summary(self._events), len(self._events))

    def after(self, position: int, timeout: float) -> tuple[list, bool]:
        """The events from ``position``, waiting up to ``timeout`` for one, and whether they are the last."""
        with self._changed:
            self._changed.wait_for(lambda: self._ended or len(self._events) > position, timeout)
            return self._events[position:], self._ended


class _Turn:
    def __init__(self, conversation_id: str, number: int):
        self.conversation_id = conversation_id
        self.number = number
        self.events = Events()
        self.guard = threading.Lock()   # orders stop requests against the spawn
        self.stop: str | None = None    # "cancelled" or "interrupted" once requested
        self.proc = None
        self.driver_done = self.settled = False
        self.pending = set()            # call IDs without a result yet
        self.called = set()             # every call ID
        self.meta = {}
        self.native = {}
        self.reply = []
        self.streamed = 0               # UTF-16 units of all reply text received
        self.thinking = None            # the open block: its ``index``, ``at``, ``after`` and pieces of ``text``
        self.blocks = 0                 # how many blocks of thinking were started
        self.done = threading.Event()
        self.files = ()


def _classified(code) -> str:
    return code if code in RUNTIME_ERROR_CODES else "runtime_failed"


def _outcome(stop, finals, exit_code, exit_error) -> tuple[str, str | None]:
    if stop:
        return stop, None
    if len(finals) == 1:
        final = finals[0]
        if final.ok and exit_code == 0:
            return "completed", None
        if not final.ok and final.error_code:
            return "failed", _classified(final.error_code)
    return "failed", _classified(exit_error())


def _ending(status: str, error_code: str | None = None, reply: str = "") -> dict:
    """Fields of a turn's ``end`` record; only a completed turn keeps a reply and returns the turn to the user."""
    fields = {"status": status}
    if error_code:
        fields["error_code"] = error_code
    reason = REASONS[error_code] if error_code else REASONS.get(status)
    if reason:
        fields["reason"] = reason
    if status == "completed":
        fields["reply"] = reply
    fields["next_actor"] = "user" if status == "completed" else "agent"
    return fields


class Turns:
    def __init__(self, store: Store, cwd: str, lookup):
        self.store = store
        self.cwd = cwd
        self.lookup = lookup            # runtime name -> description or None
        self._guard = threading.Lock()
        # Per conversation: the turn lock, and an entry lock that orders turn starts against ``when_idle``.
        self._locks: dict[str, tuple[threading.Lock, threading.Lock]] = {}
        self._running: dict[str, _Turn] = {}

    def _conversation_locks(self, conversation_id: str) -> tuple[threading.Lock, threading.Lock]:
        with self._guard:
            return self._locks.setdefault(conversation_id, (threading.Lock(), threading.Lock()))

    def when_idle(self, conversation_id: str, change):
        """Run ``change()`` between turns and return its result; ``Busy`` while a turn is in progress.

        No turn of this conversation starts while ``change`` runs: a turn sent at
        that moment waits for it and then launches with what it saved.
        """
        lock, entry = self._conversation_locks(conversation_id)
        with entry:
            if lock.locked():
                raise Busy(conversation_id)
            return change()

    def start(self, conversation_id: str, text: str, timezone=None) -> Events:
        """Record the user message and run the turn.

        The sender reads the returned events from position 0.
        ``timezone`` is the sending device's zone name, for this turn's clock line and its tools.
        """
        lock, entry = self._conversation_locks(conversation_id)
        with entry:  # the turn lock is only ever taken here, so ``when_idle`` can rely on its state
            acquired = lock.acquire(blocking=False)
        if not acquired:
            raise Busy(conversation_id)
        try:
            saved = self.store.records(conversation_id)
            turn = _Turn(conversation_id, saved[-1]["turn"] + 1 if saved else 1)
            turn.meta = self.store.meta(conversation_id)
            user = self.store.append(conversation_id, turn.number, "user", text=text, next_actor="agent",
                                     **{key: turn.meta[key] for key in ("runtime", "model", "effort")})
            turn.events.put(("turn_started", {"seq": user["seq"], "turn": turn.number}))
            with self._guard:
                self._running[conversation_id] = turn
        except BaseException:
            lock.release()
            raise
        threading.Thread(target=self._run, args=(turn, text, lock, timezone), daemon=True).start()
        return turn.events

    def events(self, conversation_id: str) -> Events | None:
        """The running turn's events; None when no turn runs."""
        with self._guard:
            turn = self._running.get(conversation_id)
        return turn and turn.events

    def cancel(self, conversation_id: str, number: int | None = None) -> bool:
        """Cancel the running turn and return once its final record is written.

        False when none runs, or when ``number`` is given and another turn is the one running.
        """
        return self._stop(conversation_id, "cancelled", number)

    def shutdown(self) -> None:
        """Close every running turn as interrupted before the server exits."""
        with self._guard:
            running = list(self._running)
        for conversation_id in running:
            self._stop(conversation_id, "interrupted")

    def _stop(self, conversation_id: str, status: str, number: int | None = None) -> bool:
        with self._guard:
            turn = self._running.get(conversation_id)
        if turn is None or number not in (None, turn.number):
            return False
        stop_error = None
        with turn.guard:
            accepted = not turn.settled     # a stop is accepted until the outcome is decided
            if accepted and turn.stop is None:
                turn.stop = status
                try:
                    self.store.append(turn.conversation_id, turn.number, "stop", status=status)
                except Exception as error:
                    stop_error = error  # Still stop owned work if durable acknowledgment fails.
        turn.done.wait()
        if stop_error is not None:
            raise stop_error
        return accepted

    def _run(self, turn: _Turn, text: str, lock: threading.Lock, timezone) -> None:
        try:
            status, error_code = self._drive(turn, text, timezone)
        except Exception as error:
            status, error_code = "failed", ("session_unavailable" if isinstance(error, NativeHistoryUnavailable)
                                             else "runtime_failed")
        with turn.guard:
            turn.driver_done = True
        if turn.proc is not None:
            proc = turn.proc
            _signal_driven_group(proc, signal.SIGKILL)
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                stream.close()
            try:
                proc.wait(timeout=procs.TERM_WAIT_SECONDS)
            except TimeoutExpired:
                print("Agent child did not exit after cleanup.", file=sys.stderr)
        for path in turn.files:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                print("Agent launch file cleanup failed.", file=sys.stderr)
        with turn.guard:
            if turn.stop:
                status, error_code = turn.stop, None
            turn.settled = True
            self._end_thinking(turn)
            for call_id in sorted(turn.pending):
                self.store.append(turn.conversation_id, turn.number, "tool_result",
                                  call_id=call_id, result=None, outcome="uncertain")
            end = self.store.append(turn.conversation_id, turn.number, "end",
                                    **_ending(status, error_code, "".join(turn.reply)))
        with self._guard:
            del self._running[turn.conversation_id]
        lock.release()
        turn.done.set()
        final = []
        if status != "interrupted":
            fields = {key: end[key] for key in ("seq", "turn", "next_actor", "error_code", "reason") if key in end}
            final = [(f"turn_{status}", fields)]
        turn.events.end(*final)

    def _drive(self, turn: _Turn, text: str, timezone) -> tuple[str, str | None]:
        meta = turn.meta
        name = meta["runtime"]
        runtime = self.lookup(name)
        records = self.store.records(turn.conversation_id)
        clock = assistant_mode.context_update(timezone=timezone)
        executable = shutil.which(runtime.executable) if runtime else None
        if not executable:
            return "failed", "runtime_not_installed"
        turn.native = dict(meta["native"])
        model = meta["model"]
        family = meta.get("model_family")
        if family is not None:
            model = meta.get("model_identity")
            if not isinstance(model, str) or model_family(model) != family:
                return "failed", "model_or_effort_rejected"
        if turn.native and not _valid_session(turn.native, name):
            raise NativeHistoryUnavailable()
        if not turn.native and any(row["type"] == "launch" for row in records):
            raise NativeHistoryUnavailable()
        context = TurnContext(turn.conversation_id, turn.number, Path(self.cwd), self.store.root / "turns",
                              context_update=clock,
                              tool_env=assistant_mode.tool_env(turn.conversation_id, turn.number, timezone))
        launch_with = runtime.launch(model, meta["effort"], dict(turn.native), context)
        turn.files = launch_with.files
        argv = [executable, *launch_with.argv]
        env = procs.clean_env({**os.environ, **launch_with.env, **context.tool_env})
        with turn.guard:
            if turn.stop:
                return turn.stop, None
            proc = procs.spawn(argv, self.cwd, env)
            turn.proc = proc
            launch = {key: meta[key] for key in ("runtime", "model", "effort")}
            child = procs.identity(proc.pid)
            if child is None or child["pgid"] != proc.pid:
                raise RuntimeError("native child identity unavailable")
            self.store.append(turn.conversation_id, turn.number, "launch", **launch, child=child, argv=argv, clock=clock)
        return self._read_cli(turn, proc, runtime, text)

    def _read_cli(self, turn, proc, runtime, text):
        # Keep the process-group leader unreaped until owned pipes have drained.
        pipes = _CLIPipes(proc, text)
        finals = []
        error = None

        def pump(wait):
            nonlocal error
            for line in pipes.poll(wait):
                if error is not None:
                    continue
                try:
                    for item in runtime.parse(line):
                        if isinstance(item, Final):
                            finals.append(item)
                        elif isinstance(item, Native):
                            if (not _valid_session(item.data, turn.meta["runtime"])
                                    or any(k in turn.native and turn.native[k] != v for k, v in item.data.items())):
                                raise NativeHistoryUnavailable()
                            turn.native.update(item.data)
                            self.store.set_native(turn.conversation_id, turn.native)
                        else:
                            self._event(turn, item)
                except Exception as failure:
                    error = failure

        with _watch_unreaped_exit(proc) as exited:
            def drain(seconds):
                deadline = time.monotonic() + seconds
                while (not pipes.eof or not exited()) and (remaining := deadline - time.monotonic()) > 0:
                    pump(min(50, max(1, int(remaining * 1000))))

            try:
                while not turn.stop and error is None and not exited():
                    pump(50)
            finally:
                stopping = turn.stop or error is not None
                if stopping or not pipes.eof:
                    _signal_driven_group(proc, signal.SIGTERM)
                pipes.close_input()
                drain(procs.TERM_WAIT_SECONDS)
                if not (pipes.eof and exited()):
                    _signal_driven_group(proc, signal.SIGKILL)
                    drain(procs.TERM_WAIT_SECONDS)
                proc.wait(timeout=procs.TERM_WAIT_SECONDS)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    stream.close()
                turn.proc = None
        if error is not None:
            raise error
        if not pipes.eof:
            return "failed", "runtime_failed"
        return _outcome(turn.stop, finals, proc.returncode,
                        lambda: runtime.exit_error(proc.returncode, pipes.stderr.decode("utf-8", errors="replace")))

    def _event(self, turn: _Turn, item) -> None:
        """Consume public runtime events synchronously, before the driver proceeds."""
        with turn.guard:
            if turn.settled or turn.driver_done:
                return
            if not isinstance(item, Thinking):
                self._end_thinking(turn)
            # A stopped CLI's late calls are still saved, and a result only when it is the tool's own;
            # neither is streamed.
            if turn.stop and not (isinstance(item, ToolCall) or isinstance(item, ToolResult) and item.result is not None):
                return
            # A CLI's printed calls are for display and never fail its reply.
            if (isinstance(item, ToolCall) and item.call_id in turn.called or
                    isinstance(item, ToolResult) and item.call_id not in turn.pending):
                return
            if isinstance(item, Text):
                self.store.append(turn.conversation_id, turn.number, "assistant_fragment", text=item.text)
                turn.events.put(("text", {"turn": turn.number, "text": item.text}))
                turn.reply.append(item.text)
                turn.streamed += utf16_length(item.text)
            elif isinstance(item, Thinking):
                self._think(turn, item)
            elif isinstance(item, ToolCall):
                self.store.append(turn.conversation_id, turn.number, "tool_call", call_id=item.call_id,
                                  name=item.name, arguments=item.arguments)
                turn.pending.add(item.call_id)
                turn.called.add(item.call_id)
                if not turn.stop:
                    turn.events.put(("call_started", {"turn": turn.number, "call_id": item.call_id,
                                                      "tool": tool_label(item.name), "at": turn.streamed}))
            elif isinstance(item, ToolResult):
                self.store.append(turn.conversation_id, turn.number, "tool_result", call_id=item.call_id,
                                  result=item.result, outcome=item.outcome)
                turn.pending.remove(item.call_id)
                if not turn.stop:
                    turn.events.put(("call_ended", {"turn": turn.number, "call_id": item.call_id,
                                                    "outcome": item.outcome}))
            else:
                raise ValueError("unsupported runtime event")

    def _think(self, turn: _Turn, piece: Thinking) -> None:
        """Stream one piece, in the open block when it has the same place in the reply, else in a new one."""
        after = len(turn.called)
        block = turn.thinking
        if block and (block["at"], block["after"]) != (turn.streamed, after):
            self._end_thinking(turn)
            block = None
        if block is None:
            if not piece.text.strip():
                return
            block = turn.thinking = {"index": turn.blocks, "at": turn.streamed, "after": after, "text": []}
            turn.blocks += 1
        block["text"].append(piece.text)
        turn.events.put(("thinking", {"turn": turn.number, **block, "text": piece.text}))

    def _end_thinking(self, turn: _Turn) -> None:
        """Save the open block of thinking, if there is one."""
        block, turn.thinking = turn.thinking, None
        if block:
            self.store.append(turn.conversation_id, turn.number, "thinking", text="".join(block["text"]),
                              at=block["at"], after=block["after"])


@contextmanager
def _watch_unreaped_exit(proc):
    """Observe process exit without releasing the leader's PID."""
    if hasattr(os, "waitid"):
        yield lambda: os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
        return
    # Darwin Python exposes kqueue but does not expose waitid.
    with closing(select.kqueue()) as watcher:
        event = select.kevent(proc.pid, filter=select.KQ_FILTER_PROC,
                              flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                              fflags=select.KQ_NOTE_EXIT)
        try:
            watcher.control([event], 0, 0)
        except ProcessLookupError:
            # The child exited before registration. It has not been reaped.
            yield lambda: True
        else:
            exited = False

            def observed_exit():
                nonlocal exited
                exited = exited or bool(watcher.control(None, 1, 0))
                return exited

            yield observed_exit


class _CLIPipes:
    """Nonblocking CLI stdin, JSON lines and a bounded stderr tail."""

    def __init__(self, proc, text: str):
        self.poller = select.poll()
        self.input = proc.stdin
        self.stdout_fd, self.stderr_fd = proc.stdout.fileno(), proc.stderr.fileno()
        self.output_fds = {self.stdout_fd, self.stderr_fd}
        self.prompt = memoryview(text.encode("utf-8"))
        self.stdout = bytearray()
        self.stderr = bytearray()
        for fd in self.output_fds:
            os.set_blocking(fd, False)
            self.poller.register(fd, select.POLLIN)
        os.set_blocking(self.input.fileno(), False)
        self.poller.register(self.input.fileno(), select.POLLOUT)

    @property
    def eof(self):
        return not self.output_fds

    def close_input(self):
        if not self.input.closed:
            self.poller.unregister(self.input.fileno())
            self.input.close()

    def poll(self, timeout_ms):
        for fd, _ in self.poller.poll(timeout_ms):
            if fd not in self.output_fds:
                try:
                    self.prompt = self.prompt[os.write(fd, self.prompt):]
                except BrokenPipeError:
                    self.close_input()
                except BlockingIOError:
                    pass
                else:
                    if not self.prompt:
                        self.close_input()
                continue
            try:
                chunk = os.read(fd, 65536)
            except BlockingIOError:
                continue
            if not chunk:
                self.poller.unregister(fd)
                self.output_fds.remove(fd)
            if fd == self.stderr_fd:
                self.stderr.extend(chunk)
                del self.stderr[:max(0, len(self.stderr) - STDERR_KEPT_CHARS)]
            else:
                self.stdout.extend(chunk)
                lines = self.stdout.split(b"\n")
                self.stdout = lines.pop()
                if not chunk and self.stdout:
                    lines.append(self.stdout)
                    self.stdout = bytearray()
                for line in lines:
                    yield line.decode("utf-8", errors="replace").rstrip("\r")


def _signal_driven_group(proc, sig: signal.Signals) -> bool:
    if proc.returncode is not None:
        return False  # An already reaped leader no longer pins the group ID.
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        if sys.platform == "darwin":
            # Darwin may return EPERM for a group containing only a zombie leader.
            try:
                os.getpgid(proc.pid)
            except ProcessLookupError:
                return True
            except OSError:
                pass
        return False
    except OSError:
        return False
    return True


def recover(store: Store) -> None:
    """Close open turns with their saved stop intent or interruption; relaunch nothing."""
    for meta in store.all():
        records = store.records(meta["id"])
        pending = open_turn(records)
        if pending is None:
            continue
        procs.terminate_owned(pending["child"])
        calls = {r["call_id"] for r in records if r["turn"] == pending["turn"] and r["type"] == "tool_call"}
        results = {r["call_id"] for r in records if r["turn"] == pending["turn"] and r["type"] == "tool_result"}
        for call_id in sorted(calls - results):
            store.append(meta["id"], pending["turn"], "tool_result",
                         call_id=call_id, result=None, outcome="uncertain")
        stop = next((r["status"] for r in reversed(records)
                     if r["turn"] == pending["turn"] and r["type"] == "stop"), "interrupted")
        store.append(meta["id"], pending["turn"], "end", **_ending(stop))
