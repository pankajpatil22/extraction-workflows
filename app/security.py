from copy import deepcopy
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from typing import Literal
from pydantic import BaseModel, Field
from .config import settings

GLOBAL_ORG = "__global__"
METADATA_KINDS = {"report_template", "report_assignment", "report_component", "report_brand_asset", "output_mapping", "workflow", "prompt", "label", "binding", "binding_head", "action", "action_manifest", "source_rule", "extraction_schema", "document_classification"}

class Identity(BaseModel):
    sub: str
    org: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    role: Literal["platform_admin", "professional"]
    projects: list[str] = []
    reports: list[str] = []

def identity(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
    if settings.local_auth_disabled:
        # Fixed identity: never derive tenant, role, or memberships from request data.
        return Identity(sub="local-development", org="demo", role="platform_admin",
                        projects=["project-demo"], reports=["report-demo"])
    if auth is None:
        raise HTTPException(401, "Bearer authentication required", headers={"WWW-Authenticate": "Bearer"})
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
    if r.org == GLOBAL_ORG and r.kind in METADATA_KINDS:
        return
    if r.org != u.org:
        raise HTTPException(404, "Not found")
    if r.kind not in METADATA_KINDS:
        scope(u, r.project, r.report)


def configure_openapi_auth(app):
    """Hide Bearer requirements only in the same strictly local bypass mode."""
    original_openapi = app.openapi

    def openapi():
        # Do not mutate FastAPI's cached authenticated schema.
        schema = deepcopy(original_openapi())
        if settings.local_auth_disabled:
            schema.pop("security", None)
            for path in schema.get("paths", {}).values():
                for method, operation in path.items():
                    if method in {"get", "put", "post", "delete", "options", "head", "patch", "trace"}:
                        operation.pop("security", None)
            schemes = schema.get("components", {}).get("securitySchemes", {})
            schemes.pop("HTTPBearer", None)
            if not schemes:
                schema.get("components", {}).pop("securitySchemes", None)
        return schema

    app.openapi = openapi
