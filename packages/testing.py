"""Scratch storage for component tests, outside every checkout because it holds records."""
import os
import tempfile
from pathlib import Path

from .paths import default_home, private_dir

TEST_HOME_SETTING = "DIET_TRACKER_TEST_HOME"


def scratch() -> Path:
    """A new empty private folder. The test removes it."""
    chosen = os.environ.get(TEST_HOME_SETTING)
    base = Path(chosen).expanduser().absolute() if chosen else default_home().parent / "Diet Tracker Dev" / "unit"
    private_dir(base)
    return Path(tempfile.mkdtemp(dir=base))
