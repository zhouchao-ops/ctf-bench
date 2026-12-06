"""System Python including distribution NumPy and reverse-engineering libraries."""

import json
import os
import sys

from process_run import run


def main():
    try:
        values = json.load(sys.stdin)
        env = {**os.environ, "TERM": "dumb", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        return run(
            ["/usr/bin/python3", "-u", "-c", values["code"]],
            values.get("stdin", "").encode(),
            values.get("timeout", 120),
            env,
        )
    except (KeyError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
