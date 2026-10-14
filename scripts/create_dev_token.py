"""Local token issuer for development only. Never expose this script as an API."""
import argparse
from datetime import datetime, timedelta, timezone
import jwt
from app.config import settings

p = argparse.ArgumentParser()
p.add_argument("--role", choices=["platform_admin", "professional"], default="platform_admin")
p.add_argument("--org", default="demo")
p.add_argument("--project", default="project-demo")
p.add_argument("--report", default="report-demo")
a = p.parse_args()
if len(settings.jwt_secret) < 32:
    raise SystemExit("Set JWT_SECRET first")
print(jwt.encode({"sub": "dev-" + a.role, "org": a.org, "role": a.role, "projects": [a.project], "reports": [a.report], "iss": settings.jwt_issuer, "aud": settings.jwt_audience, "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, settings.jwt_secret, algorithm="HS256"))
