"""Where this app keeps its private data: one folder outside every checkout.

The chat service and the diet records both live under ``home()``; each creates its own
folders there as 0700 and its files as 0600.
"""
import os
import sys
from pathlib import Path

HOME_SETTING = "DIET_TRACKER_HOME"


def default_home() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Diet Tracker"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "diet-tracker"


def home() -> Path:
    chosen = os.environ.get(HOME_SETTING)
    return Path(chosen).expanduser().absolute() if chosen else default_home()


def private_dir(path: Path) -> None:
    """Create ``path`` and its missing parents, readable by this user only."""
    for folder in reversed([p for p in (path, *path.parents) if not p.exists()]):
        folder.mkdir(mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)


def write_private(path: Path, data: str | bytes) -> None:
    """Replace ``path`` whole, readable by this user only; a reader sees the old or the new file."""
    pending = path.with_name(path.name + ".tmp")
    with os.fdopen(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as handle:
        handle.write(data.encode("utf-8") if isinstance(data, str) else data)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(pending, 0o600)
    os.replace(pending, path)
