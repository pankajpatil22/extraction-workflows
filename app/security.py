import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import Literal
from pydantic import BaseModel, Field
from .config import settings

class Identity(BaseModel):
    sub: str
    org: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    role: Literal["platform_admin", "professional"]
    projects: list[str] = []
    reports: list[str] = []

def identity(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    if len(settings.jwt_secret) < 32:
        raise HTTPException(503, "Configure JWT_SECRET with at least 32 characters")
    try:
        claims = jwt.decode(auth.credentials, settings.jwt_secret, algorithms=["HS256"], issuer=settings.jwt_issuer, audience=settings.jwt_audience, options={"require": ["exp", "sub", "org", "role"]})
        return Identity.model_validate(claims)
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(401, "Invalid authentication")

def admin(u):
    if u.role != "platform_admin":
        raise HTTPException(403, "Platform administrator required")

def scope(u, project="", report=""):
    # Even administrators cannot cross the tenant encoded in their trusted token.
    if u.role != "platform_admin" and (not project or project not in u.projects or (report and report not in u.reports)):
        raise HTTPException(403, "Project/report access denied")

def access(u, r):
    if r.org != u.org:
        raise HTTPException(404, "Not found")
    if r.kind not in {"workflow", "prompt", "label", "binding"}:
        scope(u, r.project, r.report)
