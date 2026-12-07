"""CLI entrypoint for the persistent key-value store."""

import sys

from kvstore.engine import KVEngine
from kvstore.index import KVIndex
from kvstore.storage import DEFAULT_DB_PATH, load_log


def run_cli() -> None:
    index = KVIndex()
    load_log(index, DEFAULT_DB_PATH)
    engine = KVEngine(index, DEFAULT_DB_PATH)

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        output, should_exit = engine.execute(line)
        if output is not None:
            print(output, file=sys.stdout, flush=True)
        if should_exit:
            break


if __name__ == "__main__":
    run_cli()