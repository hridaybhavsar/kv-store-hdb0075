"""Custom linear-list index implementation (no built-in dict or set)."""

import time


class KVIndex:
    """Stores records as [key, kind, data, expires_at] in a plain Python list."""

    def __init__(self) -> None:
        self._entries: list[list[object]] = []

    def clone(self) -> "KVIndex":
        """Create a shallow-copied independent index snapshot for transaction reads."""
        copy_idx = KVIndex()
        for entry in self._entries:
            kind = entry[1]
            data = entry[2]
            if kind == "hash" and isinstance(data, list):
                cloned_data = [[pair[0], pair[1]] for pair in data]
            elif kind == "list" and isinstance(data, list):
                cloned_data = list(data)
            else:
                cloned_data = data
            copy_idx._entries.append([entry[0], kind, cloned_data, entry[3]])
        return copy_idx

    def clear(self) -> None:
        """Remove all entries from the index."""
        self._entries = []

    @staticmethod
    def _is_expired(entry: list[object], now: float | None = None) -> bool:
        expires_at = entry[3]
        if expires_at is None:
            return False
        current = time.time() if now is None else now
        return current >= float(expires_at)

    def _purge_if_expired(self, entry: list[object], now: float | None = None) -> bool:
        if self._is_expired(entry, now):
            self._entries.remove(entry)
            return True
        return False

    def _find_entry(self, key: str, purge_expired: bool = True) -> list[object] | None:
        now = time.time()
        for entry in list(self._entries):
            if entry[0] == key:
                if purge_expired and self._purge_if_expired(entry, now):
                    return None
                return entry
        return None

    def set_string(self, key: str, value: str, expires_at: float | None = None) -> None:
        """Set a string key using last-write-wins semantics."""
        existing = self._find_entry(key, purge_expired=True)
        if existing is not None:
            existing[1] = "string"
            existing[2] = value
            existing[3] = expires_at
            return
        self._entries.append([key, "string", value, expires_at])

    def get_value(self, key: str) -> str | None:
        """Retrieve a string or counter value by key, or None if missing/expired."""
        entry = self._find_entry(key, purge_expired=True)
        if entry is None:
            return None
        kind = entry[1]
        data = entry[2]
        if kind in ("string", "counter"):
            return str(data)
        return None

    def exists(self, key: str) -> int:
        """Return 1 if key exists and is not expired, else 0."""
        return 1 if self._find_entry(key, purge_expired=True) is not None else 0

    def delete(self, key: str) -> int:
        """Delete a key if present; return 1 if deleted, else 0."""
        entry = self._find_entry(key, purge_expired=True)
        if entry is None:
            return 0
        self._entries.remove(entry)
        return 1

    def expire(self, key: str, seconds: int) -> int:
        """Set TTL in seconds from now on an existing key; return 1 if set, else 0."""
        entry = self._find_entry(key, purge_expired=True)
        if entry is None:
            return 0
        entry[3] = time.time() + int(seconds)
        return 1

    def ttl(self, key: str) -> int:
        """Return remaining TTL in seconds, -1 if persistent, or -2 if missing/expired."""
        now = time.time()
        entry = self._find_entry(key, purge_expired=False)
        if entry is None:
            return -2
        if self._purge_if_expired(entry, now):
            return -2
        expires_at = entry[3]
        if expires_at is None:
            return -1
        remaining = int(float(expires_at) - now)
        return remaining if remaining >= 0 else -2

    def range_keys(self, start: str, end: str) -> list[str]:
        """Return sorted active keys matching start (and end when non-empty)."""
        now = time.time()
        matched: list[str] = []
        open_end = end == ""
        for entry in list(self._entries):
            if self._purge_if_expired(entry, now):
                continue
            key_str = str(entry[0])
            in_range = key_str >= start if open_end else (start <= key_str <= end)
            if in_range:
                matched.append(key_str)
        matched.sort()
        return matched

    def hset(self, hash_name: str, field: str, value: str) -> None:
        """Set field=value inside a hash stored as a list of [field, value] pairs."""
        entry = self._find_entry(hash_name, purge_expired=True)
        if entry is None:
            pairs: list[list[str]] = [[field, value]]
            self._entries.append([hash_name, "hash", pairs, None])
            return
        if entry[1] != "hash":
            entry[1] = "hash"
            entry[2] = [[field, value]]
            entry[3] = None
            return
        pairs = entry[2]  # type: ignore[assignment]
        for pair in pairs:
            if pair[0] == field:
                pair[1] = value
                return
        pairs.append([field, value])

    def hget(self, hash_name: str, field: str) -> str | None:
        """Get field value from a hash, or None if not found."""
        entry = self._find_entry(hash_name, purge_expired=True)
        if entry is None or entry[1] != "hash":
            return None
        pairs = entry[2]  # type: ignore[assignment]
        for pair in pairs:
            if pair[0] == field:
                return str(pair[1])
        return None

    def hgetall(self, hash_name: str) -> list[str]:
        """Return alternating [field1, val1, field2, val2, ...] for a hash."""
        entry = self._find_entry(hash_name, purge_expired=True)
        if entry is None or entry[1] != "hash":
            return []
        pairs = entry[2]  # type: ignore[assignment]
        flat: list[str] = []
        for pair in pairs:
            flat.append(str(pair[0]))
            flat.append(str(pair[1]))
        return flat

    def push_list(self, key: str, value: str, prepend: bool) -> int:
        """LPUSH (prepend=True) or RPUSH (prepend=False) onto a list key."""
        entry = self._find_entry(key, purge_expired=True)
        if entry is None:
            items: list[str] = [value]
            self._entries.append([key, "list", items, None])
            return 1
        if entry[1] != "list":
            entry[1] = "list"
            entry[2] = [value]
            entry[3] = None
            return 1
        items = entry[2]  # type: ignore[assignment]
        if prepend:
            items.insert(0, value)
        else:
            items.append(value)
        return len(items)

    def pop_list(self, key: str, pop_left: bool) -> str | None:
        """LPOP (pop_left=True) or RPOP (pop_left=False) from a list key."""
        entry = self._find_entry(key, purge_expired=True)
        if entry is None or entry[1] != "list":
            return None
        items = entry[2]  # type: ignore[assignment]
        if not items:
            return None
        if pop_left:
            return str(items.pop(0))
        return str(items.pop())

    def lrange(self, key: str, start: int, stop: int) -> list[str]:
        """Return inclusive slice [start:stop+1] of a list supporting negative indices."""
        entry = self._find_entry(key, purge_expired=True)
        if entry is None or entry[1] != "list":
            return []
        items = entry[2]  # type: ignore[assignment]
        n = len(items)
        if n == 0:
            return []
        s = n + start if start < 0 else start
        e = n + stop if stop < 0 else stop
        s = max(s, 0)
        if e >= n:
            e = n - 1
        if s > e or s >= n:
            return []
        return [str(x) for x in items[s : e + 1]]

    def incr_decr(self, key: str, delta: int) -> int:
        """Increment or decrement a numeric key by delta and return the new integer."""
        entry = self._find_entry(key, purge_expired=True)
        if entry is None:
            current = 0
            next_val = current + delta
            self._entries.append([key, "counter", str(next_val), None])
            return next_val
        try:
            current = int(str(entry[2]))
        except ValueError:
            current = 0
        next_val = current + delta
        entry[1] = "counter"
        entry[2] = str(next_val)
        return next_val

    def apply_record(self, record: dict[str, object]) -> None:
        """Apply a persisted operation record dictionary to the in-memory index."""
        op = record.get("op")
        if op == "set":
            key = str(record["key"])
            value = str(record["value"])
            expires_at = record.get("expires_at")
            exp_val = float(expires_at) if expires_at is not None else None
            self.set_string(key, value, expires_at=exp_val)
        elif op == "del":
            self.delete(str(record["key"]))
        elif op == "expire":
            key = str(record["key"])
            expires_at = record.get("expires_at")
            entry = self._find_entry(key, purge_expired=False)
            if entry is not None and expires_at is not None:
                entry[3] = float(expires_at)
        elif op == "hset":
            self.hset(str(record["hash"]), str(record["field"]), str(record["value"]))
        elif op == "lpush":
            self.push_list(str(record["key"]), str(record["value"]), prepend=True)
        elif op == "rpush":
            self.push_list(str(record["key"]), str(record["value"]), prepend=False)
        elif op == "lpop":
            self.pop_list(str(record["key"]), pop_left=True)
        elif op == "rpop":
            self.pop_list(str(record["key"]), pop_left=False)
        elif op == "incr_decr":
            self.incr_decr(str(record["key"]), int(record["delta"]))  # type: ignore[arg-type]
        elif op == "flushdb":
            self.clear()