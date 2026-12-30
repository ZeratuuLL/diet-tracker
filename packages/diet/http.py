"""The dashboard's requests: ``GET /v1/dashboard/...``, answered from the saved records."""
from pathlib import Path


def handle(parts: list[str], home: Path) -> tuple[int, dict]:
    """The status and JSON body for the path parts after ``/v1/dashboard``."""
    return 404, {"error": {"code": "not_found", "message": "No such route."}}
