"""Runtime descriptions by name, imported on first use.

Each named module in this package exposes its description as ``RUNTIME`` (see
``base.Runtime``).
"""
import importlib

from .base import Runtime

_MODULES = {"codex-local": "codex_local", "claude-code-local": "claude_code_local"}


def get(name: str) -> Runtime | None:
    if name not in _MODULES:
        return None
    return importlib.import_module(f"{__name__}.{_MODULES[name]}").RUNTIME


def available() -> list[Runtime]:
    return [get(name) for name in _MODULES]
