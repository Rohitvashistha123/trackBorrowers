"""Entrypoint for the CovenantIQ CS Command Center."""

from __future__ import annotations

import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from command_center.db import initialize
from command_center.seed import seed_demo_data
from command_center.server import CommandCenterApp, serve


def main() -> None:
    data_dir = Path(os.environ.get("COMMAND_CENTER_DATA_DIR", str(ROOT / "work")))
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = os.environ.get("COMMAND_CENTER_DB", str(data_dir / "command_center.db"))
    host = os.environ.get("COMMAND_CENTER_HOST", "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    port = int(os.environ.get("COMMAND_CENTER_PORT") or os.environ.get("PORT") or "8876")

    initialize(db_path)
    seed_demo_data(db_path)
    serve(CommandCenterApp(db_path), host, port)


if __name__ == "__main__":
    main()
