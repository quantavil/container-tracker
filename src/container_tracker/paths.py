"""Where private data lives: outside the project, so it cannot be committed."""

import os
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    path = Path(base) / "container-tracker"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)  # shipment data
    return path
