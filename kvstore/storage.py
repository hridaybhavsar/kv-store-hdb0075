"""Append-only persistence layer backed by data.db."""

import json
import os
from pathlib import Path

from kvstore.index import KVIndex

DEFAULT_DB_PATH = Path("data.db")


def append_entry(record: dict[str, object], db_path: Path = DEFAULT_DB_PATH) -> None:
    """Append a single JSON record to data.db and fsync immediately."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record) + "\n"
    with open(db_path, "a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def load_log(index: KVIndex, db_path: Path = DEFAULT_DB_PATH) -> None:
    """Replay data.db line by line on startup to rebuild the in-memory index."""
    if not db_path.exists():
        return
    with open(db_path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            stripped = raw_line.strip()
            if not stripped:
                continue
            record = json.loads(stripped)
            index.apply_record(record)