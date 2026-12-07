"""Unit tests for KVIndex, append-only storage, and KVEngine."""

import time
from pathlib import Path

from kvstore.engine import KVEngine
from kvstore.index import KVIndex
from kvstore.storage import load_log


def test_set_get_overwrite_and_missing(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    idx = KVIndex()
    eng = KVEngine(idx, db)

    assert eng.execute("GET missing")[0] == ""
    assert eng.execute("SET alpha first")[0] == "OK"
    assert eng.execute("GET alpha")[0] == "first"
    assert eng.execute("SET alpha second")[0] == "OK"
    assert eng.execute("GET alpha")[0] == "second"


def test_persistence_after_restart(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    idx1 = KVIndex()
    eng1 = KVEngine(idx1, db)
    eng1.execute("SET user hdb0075")
    eng1.execute("SET user hriday")
    assert db.exists()

    idx2 = KVIndex()
    load_log(idx2, db)
    eng2 = KVEngine(idx2, db)
    assert eng2.execute("GET user")[0] == "hriday"


def test_del_exists_mset_mget_and_range(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    eng = KVEngine(KVIndex(), db)

    assert eng.execute("MSET b 2 a 1 c 3")[0] == "OK"
    assert eng.execute("MGET a b missing")[0] == "1\n2\n"
    assert eng.execute("EXISTS b")[0] == "1"
    assert eng.execute("DEL b")[0] == "1"
    assert eng.execute("DEL b")[0] == "0"
    assert eng.execute("EXISTS b")[0] == "0"
    assert eng.execute("RANGE a z")[0] == "a\nc\nEND"


def test_expire_and_ttl(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    eng = KVEngine(KVIndex(), db)

    assert eng.execute("TTL nokey")[0] == "-2"
    eng.execute("SET temp val")
    assert eng.execute("TTL temp")[0] == "-1"
    assert eng.execute("EXPIRE temp 1")[0] == "1"
    time.sleep(1.05)
    assert eng.execute("GET temp")[0] == ""
    assert eng.execute("TTL temp")[0] == "-2"


def test_transactions_commit_and_abort(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    eng = KVEngine(KVIndex(), db)

    assert eng.execute("BEGIN")[0] == "OK"
    eng.execute("SET k1 v1")
    assert eng.execute("GET k1")[0] == "v1"
    assert eng.execute("ABORT")[0] == "OK"
    assert eng.execute("GET k1")[0] == ""

    eng.execute("BEGIN")
    eng.execute("SET k1 v2")
    assert eng.execute("GET k1")[0] == "v2"
    assert eng.execute("COMMIT")[0] == "OK"
    assert eng.execute("GET k1")[0] == "v2"


def test_hashes_lists_counters_and_flushdb(tmp_path: Path) -> None:
    db = tmp_path / "data.db"
    eng = KVEngine(KVIndex(), db)

    eng.execute("HSET profile euid hdb0075")
    eng.execute("HSET profile role mentor")
    assert eng.execute("HGET profile euid")[0] == "hdb0075"
    assert eng.execute("HGETALL profile")[0] == "euid\nhdb0075\nrole\nmentor"

    eng.execute("RPUSH nums two")
    eng.execute("LPUSH nums one")
    eng.execute("RPUSH nums three")
    assert eng.execute("LRANGE nums 0 -1")[0] == "one\ntwo\nthree"
    assert eng.execute("LPOP nums")[0] == "one"
    assert eng.execute("RPOP nums")[0] == "three"

    assert eng.execute("INCR counter")[0] == "1"
    assert eng.execute("INCR counter")[0] == "2"
    assert eng.execute("DECR counter")[0] == "1"

    assert eng.execute("FLUSHDB")[0] == "OK"
    assert eng.execute("GET counter")[0] == ""


def test_collection_commands_replace_existing_key_type(tmp_path: Path) -> None:
    eng = KVEngine(KVIndex(), tmp_path / "data.db")

    eng.execute("SET profile plain")
    eng.execute("HSET profile role student")
    assert eng.execute("HGET profile role")[0] == "student"
    assert eng.execute("GET profile")[0] == ""

    eng.execute("SET items plain")
    eng.execute("RPUSH items first")
    assert eng.execute("LRANGE items 0 -1")[0] == "first"
    assert eng.execute("GET items")[0] == ""