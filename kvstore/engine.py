"""Command parser and execution engine for the KV store CLI."""

import shlex
import time
from pathlib import Path

from kvstore.index import KVIndex
from kvstore.storage import DEFAULT_DB_PATH, append_entry


class KVEngine:
    """Executes CLI commands against KVIndex with append-only persistence and transactions."""

    def __init__(self, index: KVIndex, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.index = index
        self.db_path = db_path
        self._in_tx = False
        self._tx_records: list[dict[str, object]] = []
        self._tx_index: KVIndex | None = None

    def _active_index(self) -> KVIndex:
        if self._in_tx and self._tx_index is not None:
            return self._tx_index
        return self.index

    def _stage_or_persist(self, record: dict[str, object], apply_fn) -> None:
        if self._in_tx:
            self._tx_records.append(record)
            if self._tx_index is not None:
                apply_fn(self._tx_index)
        else:
            append_entry(record, self.db_path)
            apply_fn(self.index)

    def execute(self, line: str) -> tuple[str | None, bool]:
        """Execute a single command line and return (output_or_None, should_exit)."""
        tokens = shlex.split(line)
        if not tokens:
            return None, False

        cmd = tokens[0].upper()

        if cmd == "EXIT":
            return None, True

        if cmd == "BEGIN":
            self._in_tx = True
            self._tx_records = []
            self._tx_index = self.index.clone()
            return "OK", False

        if cmd == "ABORT":
            self._in_tx = False
            self._tx_records = []
            self._tx_index = None
            return "OK", False

        if cmd == "COMMIT":
            if not self._in_tx:
                return "ERR no active transaction", False
            for rec in self._tx_records:
                append_entry(rec, self.db_path)
                self.index.apply_record(rec)
            self._in_tx = False
            self._tx_records = []
            self._tx_index = None
            return "OK", False

        if cmd == "SET" and len(tokens) >= 3:
            key = tokens[1]
            value = " ".join(tokens[2:])
            rec: dict[str, object] = {"op": "set", "key": key, "value": value, "expires_at": None}
            self._stage_or_persist(rec, lambda idx: idx.set_string(key, value))
            return "OK", False

        if cmd == "GET" and len(tokens) == 2:
            val = self._active_index().get_value(tokens[1])
            return ("" if val is None else val), False

        if cmd == "DEL" and len(tokens) == 2:
            key = tokens[1]
            rec = {"op": "del", "key": key}
            if self._in_tx and self._tx_index is not None:
                deleted = self._tx_index.delete(key)
                self._tx_records.append(rec)
                return str(deleted), False
            deleted = self.index.delete(key)
            append_entry(rec, self.db_path)
            return str(deleted), False

        if cmd == "EXISTS" and len(tokens) == 2:
            return str(self._active_index().exists(tokens[1])), False

        if cmd == "MSET" and len(tokens) >= 3 and (len(tokens) - 1) % 2 == 0:
            idx = 1
            while idx < len(tokens):
                k = tokens[idx]
                v = tokens[idx + 1]
                rec = {"op": "set", "key": k, "value": v, "expires_at": None}
                self._stage_or_persist(rec, lambda target, key=k, val=v: target.set_string(key, val))
                idx += 2
            return "OK", False

        if cmd == "MGET" and len(tokens) >= 2:
            results: list[str] = []
            active = self._active_index()
            for k in tokens[1:]:
                val = active.get_value(k)
                results.append("" if val is None else val)
            return "\n".join(results), False

        if cmd == "EXPIRE" and len(tokens) == 3:
            key = tokens[1]
            seconds = int(tokens[2])
            if self._active_index().exists(key) == 0:
                return "0", False
            expires_at = time.time() + seconds
            rec = {"op": "expire", "key": key, "expires_at": expires_at}
            self._stage_or_persist(
                rec, lambda target: target.expire(key, seconds)
            )
            return "1", False

        if cmd == "TTL" and len(tokens) == 2:
            return str(self._active_index().ttl(tokens[1])), False

        if cmd == "RANGE" and len(tokens) == 3:
            keys = self._active_index().range_keys(tokens[1], tokens[2])
            return "\n".join(keys + ["END"]), False

        if cmd == "HSET" and len(tokens) >= 4:
            hname = tokens[1]
            field = tokens[2]
            val = " ".join(tokens[3:])
            rec = {"op": "hset", "hash": hname, "field": field, "value": val}
            self._stage_or_persist(rec, lambda target: target.hset(hname, field, val))
            return "1", False

        if cmd == "HGET" and len(tokens) == 3:
            val = self._active_index().hget(tokens[1], tokens[2])
            return ("" if val is None else val), False

        if cmd == "HGETALL" and len(tokens) == 2:
            items = self._active_index().hgetall(tokens[1])
            return ("\n".join(items) if items else ""), False

        if cmd == "LPUSH" and len(tokens) >= 3:
            key = tokens[1]
            val = " ".join(tokens[2:])
            rec = {"op": "lpush", "key": key, "value": val}
            if self._in_tx and self._tx_index is not None:
                length = self._tx_index.push_list(key, val, prepend=True)
                self._tx_records.append(rec)
                return str(length), False
            length = self.index.push_list(key, val, prepend=True)
            append_entry(rec, self.db_path)
            return str(length), False

        if cmd == "RPUSH" and len(tokens) >= 3:
            key = tokens[1]
            val = " ".join(tokens[2:])
            rec = {"op": "rpush", "key": key, "value": val}
            if self._in_tx and self._tx_index is not None:
                length = self._tx_index.push_list(key, val, prepend=False)
                self._tx_records.append(rec)
                return str(length), False
            length = self.index.push_list(key, val, prepend=False)
            append_entry(rec, self.db_path)
            return str(length), False

        if cmd == "LPOP" and len(tokens) == 2:
            key = tokens[1]
            rec = {"op": "lpop", "key": key}
            if self._in_tx and self._tx_index is not None:
                popped = self._tx_index.pop_list(key, pop_left=True)
                self._tx_records.append(rec)
                return ("" if popped is None else popped), False
            popped = self.index.pop_list(key, pop_left=True)
            append_entry(rec, self.db_path)
            return ("" if popped is None else popped), False

        if cmd == "RPOP" and len(tokens) == 2:
            key = tokens[1]
            rec = {"op": "rpop", "key": key}
            if self._in_tx and self._tx_index is not None:
                popped = self._tx_index.pop_list(key, pop_left=False)
                self._tx_records.append(rec)
                return ("" if popped is None else popped), False
            popped = self.index.pop_list(key, pop_left=False)
            append_entry(rec, self.db_path)
            return ("" if popped is None else popped), False

        if cmd == "LRANGE" and len(tokens) == 4:
            items = self._active_index().lrange(tokens[1], int(tokens[2]), int(tokens[3]))
            return ("\n".join(items) if items else ""), False

        if cmd == "INCR" and len(tokens) == 2:
            key = tokens[1]
            rec = {"op": "incr_decr", "key": key, "delta": 1}
            if self._in_tx and self._tx_index is not None:
                val = self._tx_index.incr_decr(key, 1)
                self._tx_records.append(rec)
                return str(val), False
            val = self.index.incr_decr(key, 1)
            append_entry(rec, self.db_path)
            return str(val), False

        if cmd == "DECR" and len(tokens) == 2:
            key = tokens[1]
            rec = {"op": "incr_decr", "key": key, "delta": -1}
            if self._in_tx and self._tx_index is not None:
                val = self._tx_index.incr_decr(key, -1)
                self._tx_records.append(rec)
                return str(val), False
            val = self.index.incr_decr(key, -1)
            append_entry(rec, self.db_path)
            return str(val), False

        if cmd == "FLUSHDB":
            rec = {"op": "flushdb"}
            self._stage_or_persist(rec, lambda target: target.clear())
            return "OK", False

        return f"ERR unknown or invalid command: {line}", False