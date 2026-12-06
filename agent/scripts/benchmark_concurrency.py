#!/usr/bin/env python3
"""Local synthetic benchmark; isolated temporary database, no Docker/network/real tools."""

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

# Support `.venv/bin/python scripts/benchmark_concurrency.py`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.app import create_app
from server.models import CallContext, ToolSpec
from server.settings import Settings


async def measure(concurrency, count=24):
    with tempfile.TemporaryDirectory(prefix="toolbox-benchmark-") as directory:
        root = Path(directory)
        seed = root / "seed.yaml"
        seed.write_text("tools: []\n")
        settings = Settings(
            _env_file=None,
            mcp_token="temporary-benchmark-token-123456789",
            data_dir=root / "data",
            workspace_dir=root / "workspace",
            web_dir=root / "web",
            tools_file=seed,
            concurrency=concurrency,
        )
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            runner = app.state.bridge.runner
            runner.registry.replace(
                [
                    ToolSpec(
                        name="bench",
                        title="Benchmark",
                        description="test",
                        command=sys.executable,
                        args=["-c", "import time; time.sleep(0.15); print('ok')"],
                    )
                ]
            )
            peak = 0
            latencies = []
            running = True

            async def monitor():
                nonlocal peak
                while running:
                    start = time.monotonic()
                    await asyncio.sleep(0.005)
                    latencies.append(max(0, time.monotonic() - start - 0.005) * 1000)
                    peak = max(peak, runner.active)

            monitor_task = asyncio.create_task(monitor())
            start = time.monotonic()
            results = await asyncio.gather(
                *(
                    runner.run(
                        "bench", {}, context=CallContext(session_id="bench", agent_id=str(i))
                    )
                    for i in range(count)
                )
            )
            elapsed = time.monotonic() - start
            running = False
            await monitor_task
            assert all(r.status == "success" for r in results)
            ordered = sorted(latencies)
            return {
                "concurrency": concurrency,
                "calls": count,
                "elapsed_seconds": round(elapsed, 3),
                "calls_per_second": round(count / elapsed, 2),
                "peak_active": peak,
                "event_loop_delay_p95_ms": round(ordered[int(len(ordered) * 0.95)], 2),
            }


async def main():
    results = []
    for concurrency in (1, 4, 8):
        results.append(await measure(concurrency))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
