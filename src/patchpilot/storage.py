"""SQLite audit ledger. Each event is committed before advancing the run."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


class Ledger:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    scenario TEXT NOT NULL, mode TEXT NOT NULL, proposed_diff TEXT NOT NULL,
                    final_status TEXT NOT NULL DEFAULT 'running'
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    stage TEXT NOT NULL, payload TEXT NOT NULL
                );
            """)

    def start(self, scenario: str, mode: str, diff: str) -> str:
        run_id = uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO runs(id,scenario,mode,proposed_diff) VALUES(?,?,?,?)",
                       (run_id, scenario, mode, diff))
        return run_id

    def record(self, run_id: str, stage: str, payload: dict,
               final_status: str | None = None) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT final_status FROM runs WHERE id=?", (run_id,)).fetchone()
            if row != ("running",):
                raise ValueError("Cannot append to an unknown or completed run")
            if stage == "proposal":
                db.execute("UPDATE runs SET proposed_diff=? WHERE id=?", (payload["diff"], run_id))
            db.execute("INSERT INTO events(run_id,stage,payload) VALUES(?,?,?)",
                       (run_id, stage, json.dumps(payload)))
            if final_status is not None:
                db.execute("UPDATE runs SET final_status=? WHERE id=?", (final_status, run_id))

    def history(self) -> list[dict]:
        """Newest first, without loading traces or diffs for the entire ledger."""
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("""
                SELECT id, timestamp, scenario, mode, final_status
                FROM runs ORDER BY timestamp DESC, rowid DESC
            """)
            return [dict(row) for row in rows]

    def read(self, run_id: str) -> dict:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            result = dict(row)
            events = db.execute("SELECT timestamp,stage,payload FROM events WHERE run_id=? ORDER BY id",
                                (run_id,))
            result["events"] = [dict(event) | {"payload": json.loads(event["payload"])}
                                for event in events]
            return result
