"""SQLite dedup history.

ACID via SQLite transactions (WAL + atomic commit per run). The whole upsert of
a daily run is one transaction: either all postings are recorded or none, so a
crash mid-write never leaves a half-applied run. `seen_before` lets the exporter
flag genuinely new postings across days.
"""
from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from rolescout.models import ScoredJob

log = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    fingerprint TEXT PRIMARY KEY,
    company     TEXT NOT NULL,
    title       TEXT NOT NULL,
    location    TEXT,
    source      TEXT,
    url         TEXT,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    last_score  REAL
);
CREATE INDEX IF NOT EXISTS idx_jobs_last_seen ON jobs(last_seen);
"""


class HistoryStore:
    def __init__(self, db_path: str | Path) -> None:
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self._path, isolation_level=None, timeout=30)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
        finally:
            conn.close()

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def seen_before(self, fingerprints: Iterable[str]) -> set[str]:
        fps = list(fingerprints)
        if not fps:
            return set()
        placeholders = ",".join("?" * len(fps))
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT fingerprint FROM jobs WHERE fingerprint IN ({placeholders})", fps
            ).fetchall()
        return {r[0] for r in rows}

    def record_run(self, jobs: list[ScoredJob], run_day: str | None = None) -> None:
        """Atomically upsert all postings from a run (single transaction)."""
        run_day = run_day or date.today().isoformat()
        rows = [
            (
                sj.posting.fingerprint, sj.posting.company, sj.posting.title,
                sj.posting.location, sj.posting.source, sj.posting.url,
                run_day, run_day, sj.final_score,
            )
            for sj in jobs
        ]
        with self._connect() as conn:
            try:
                conn.execute("BEGIN")
                conn.executemany(
                    """
                    INSERT INTO jobs (fingerprint, company, title, location, source, url,
                                      first_seen, last_seen, last_score)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(fingerprint) DO UPDATE SET
                        last_seen=excluded.last_seen,
                        last_score=excluded.last_score
                    """,
                    rows,
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        log.info("Recorded %d postings to history (%s)", len(rows), self._path)
