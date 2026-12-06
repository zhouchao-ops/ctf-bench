"""Stream child output into Runner's durable logs without buffering it."""

import subprocess
import sys
import tempfile


def run(argv, payload=b"", timeout=10, env=None):
    if not 0 < timeout <= 1800:
        raise ValueError("timeout 必须介于 0 和 1800 秒")
    with tempfile.TemporaryFile() as source:
        source.write(payload)
        source.seek(0)
        with subprocess.Popen(argv, stdin=source, env=env) as child:
            try:
                code = child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                print(f"[运行超过 {timeout:g} 秒；已保留输出]", file=sys.stderr, flush=True)
                return 124
    return code if code >= 0 else 128 - code
