"""Container-local heartbeat: stale files or stopped pollers fail Docker health."""

import json
import time
from pathlib import Path

HEALTH_FILE = Path("/tmp/fliptype-worker-health.json")
MAX_AGE = 35


def write_health(ready, **data):
    content = {"ready": ready, "timestamp": time.time(), **data}
    temporary = HEALTH_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(content))
    temporary.replace(HEALTH_FILE)


def healthy():
    try:
        data = json.loads(HEALTH_FILE.read_text())
        return (
            data.get("ready") is True and 0 <= time.time() - data["timestamp"] < MAX_AGE
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


if __name__ == "__main__":
    print(
        "Worker polling heartbeat healthy"
        if healthy()
        else "Worker not ready or polling heartbeat stale; inspect worker logs"
    )
    raise SystemExit(0 if healthy() else 1)
