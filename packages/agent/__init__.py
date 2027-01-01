"""Local conversation service around the installed Codex and Claude Code runtimes.

Module map: ``store`` (owner-only metadata and append-only turn logs), ``procs``
(runtime child processes and their identity), ``runtimes`` (pluggable runtime
descriptions), ``runner`` (one turn at a time per conversation, outcome rules,
cancel and restart recovery), ``server`` (loopback HTTP and event stream) and
``cli`` (``bin/diet serve``, ``records`` and ``convert``).

The service launches a runtime and records what it says. The diet tools and the
assistant's instructions are in ``packages/diet``; nothing here interprets them.
"""
