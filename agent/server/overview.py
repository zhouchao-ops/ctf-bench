import os
import platform
import shutil
from pathlib import Path


def resources(data_dir):
    disk = shutil.disk_usage(data_dir)

    def number(path):
        try:
            value = Path(path).read_text().strip()
            return int(value) if value != "max" else None
        except (OSError, ValueError):
            return None

    return {
        "platform": platform.system(),
        "architecture": platform.machine(),
        "cpu_count": os.cpu_count(),
        "load_average": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
        "memory_bytes": number("/sys/fs/cgroup/memory.current"),
        "memory_limit_bytes": number("/sys/fs/cgroup/memory.max"),
        "disk_used_bytes": disk.used,
        "disk_total_bytes": disk.total,
    }


async def overview(store, settings, tasks, runner):
    cursor = await store.db.execute("""
        SELECT substr(started_at,1,13) AS hour, COUNT(*) AS total,
        SUM(status='success') AS success, SUM(status IN ('failed','timeout')) AS failed
        FROM runs WHERE started_at >= strftime('%Y-%m-%dT%H:%M:%S', 'now','-24 hours')
        GROUP BY hour ORDER BY hour
    """)
    trend = [dict(row) for row in await cursor.fetchall()]
    proposals = await store.entities("proposal")
    experiences = await store.entities("experience")
    return {
        "resources": resources(settings.data_dir),
        "trend": trend,
        "tasks": tasks.listing(runner.by_task),
        "recent": (await store.runs(8))["items"],
        "evolution": {
            "queued": sum(p["state"] in {"queued", "evaluating"} for p in proposals),
            "review": sum(p["state"] in {"passed", "review_required"} for p in proposals),
            "published": sum(p["state"] == "published" for p in proposals),
            "experiences": len(experiences),
            "verified": sum(e["status"] == "verified" for e in experiences),
        },
        "worker_configured": bool(settings.worker_token),
        "split_auth": bool(settings.admin_token),
        "console_no_auth": settings.console_no_auth,
        "auto_publish_tools": settings.auto_publish_tools,
    }
