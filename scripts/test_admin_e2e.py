"""Mint short-lived test identities locally; never print them or pass them in CLI arguments."""

import os
import subprocess
import time
import httpx
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
import jwt
from app.config import settings

if __name__ == "__main__":
    if len(settings.jwt_secret) < 32:
        raise SystemExit(
            "Configure JWT_SECRET and run the backend with AUTH_ENABLED=true for role-separated browser tests"
        )
    # Compose starts containers before the API is necessarily ready to serve login.
    health_url = os.getenv("UI_URL", "http://127.0.0.1:5173").rstrip("/") + "/health/ready"
    for attempt in range(60):
        try:
            if httpx.get(health_url, timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)
    else:
        raise SystemExit("Backend did not become ready through the UI proxy within 60 seconds")
    org = "ui-test-" + uuid4().hex[:12]

    def token(role):
        return jwt.encode(
            {
                "sub": "browser-" + role,
                "org": org,
                "role": role,
                "projects": ["project-demo"],
                "reports": ["report-demo", "connection-demo"],
                "iss": settings.jwt_issuer,
                "aud": settings.jwt_audience,
                "exp": datetime.now(timezone.utc) + timedelta(hours=1),
            },
            settings.jwt_secret,
            algorithm="HS256",
        )

    env = {
        **os.environ,
        "ADMIN_TOKEN": token("platform_admin"),
        "PROFESSIONAL_TOKEN": token("professional"),
    }
    subprocess.run(
        ["npm", "run", "test:e2e"],
        cwd=Path(__file__).resolve().parents[1] / "admin-ui",
        env=env,
        check=True,
    )
