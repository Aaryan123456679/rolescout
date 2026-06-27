"""Centralized logging config (structured-ish, stdout + rotating file)."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FMT = "%(asctime)s %(levelname)-7s %(name)s | %(message)s"


def configure(level: str = "INFO", log_dir: str | Path = "logs") -> None:
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level.upper())
    root.handlers.clear()

    stream = logging.StreamHandler()
    stream.setFormatter(logging.Formatter(_FMT))
    root.addHandler(stream)

    fileh = RotatingFileHandler(
        log_dir / "rolescout.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    fileh.setFormatter(logging.Formatter(_FMT))
    root.addHandler(fileh)
