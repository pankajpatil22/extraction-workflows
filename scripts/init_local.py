"""Fill missing local settings without replacing existing user configuration."""

from pathlib import Path
from urllib.parse import quote
import os
import secrets
from dotenv import dotenv_values

p = Path(".env")
existing = dotenv_values(p) if p.exists() else {}
additions = {}


def configured(name):
    return os.environ.get(name) or existing.get(name)


password = configured("APP_DB_PASSWORD")
if not password:
    if configured("DATABASE_URL"):
        raise SystemExit(
            "APP_DB_PASSWORD is missing but DATABASE_URL is already configured. Set APP_DB_PASSWORD to the existing local PostgreSQL password; the script will not replace database credentials."
        )
    password = secrets.token_hex(16)
    additions["APP_DB_PASSWORD"] = password
if not configured("DATABASE_URL"):
    additions["DATABASE_URL"] = (
        "postgresql+psycopg://engine:"
        + quote(password, safe="")
        + "@localhost:5432/engine"
    )
if not configured("JWT_SECRET"):
    additions["JWT_SECRET"] = secrets.token_hex(32)
if not configured("APP_ENV"):
    additions["APP_ENV"] = "local"
if not configured("AUTH_ENABLED"):
    additions["AUTH_ENABLED"] = "true"
if additions:
    content = p.read_text() if p.exists() else ""
    with p.open("a" if p.exists() else "x") as f:
        if content and not content.endswith("\n"):
            f.write("\n")
        f.write("\n# Missing local development settings added by init_local\n")
        for name, value in additions.items():
            f.write(name + "=" + value + "\n")
    p.chmod(0o600)
    print(
        "Added missing local settings: "
        + ", ".join(additions)
        + " (values not displayed)"
    )
else:
    print(
        ".env already contains the required local settings; preserved existing values"
    )
