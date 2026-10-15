from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import create_engine, String, JSON, DateTime, UniqueConstraint, Index
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from .config import settings

class Base(DeclarativeBase):
    pass

class Record(Base):
    """Versioned, scoped metadata. Large extraction bodies live in artifact storage."""
    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    kind: Mapped[str] = mapped_column(String(40))
    org: Mapped[str] = mapped_column(String(100))
    project: Mapped[str] = mapped_column(String(100), default="")
    report: Mapped[str] = mapped_column(String(100), default="")
    key: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(40), default="draft")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    __table_args__ = (UniqueConstraint("kind", "org", "project", "report", "key", "version"), Index("ix_scope_kind", "org", "project", "report", "kind"), Index("ix_records_administration", "kind", "org", "status", "created"))

engine = create_engine(settings.database_url, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)

def serialize(r):
    return {"id": r.id, "kind": r.kind, "organization_id": r.org, "project_id": r.project, "report_id": r.report, "key": r.key, "version": r.version, "status": r.status, "data": r.data, "created_at": r.created.isoformat()}

def get_record(s, id, kind=None, lock=False):
    r = s.get(Record, id, with_for_update=lock)
    if r is None or (kind and r.kind != kind):
        raise ValueError("Record not found")
    return r

def put(s, *, kind, org, project="", report="", key, data, status="completed", version=1):
    from sqlalchemy import select
    r = s.scalar(select(Record).where(Record.kind == kind, Record.org == org, Record.project == project, Record.report == report, Record.key == key, Record.version == version))
    if r:
        return r
    r = Record(kind=kind, org=org, project=project, report=report, key=key, version=version, data=data, status=status)
    s.add(r)
    s.flush()
    relations = {k: [data[k]] for k in ["document_id", "extraction_id", "prompt_id", "workflow_id", "execution_id", "resolution_id", "selected_fact_id", "template_id", "report_template_id", "mapping_id", "output_mapping_id", "component_id", "result_id", "proposal_id", "previous_revision_id", "composition_id"] if data.get(k)}
    relations.update({k: data[k] for k in ["fact_ids", "input_fact_ids", "supersedes"] if data.get(k)})
    for relation, targets in relations.items():
        for target in set(targets):
            # Business project/report IDs are external; only internal artifact references are linked.
            if s.get(Record, target):
                s.add(RecordLink(source_id=r.id, target_id=target, relation=relation))
    if kind == "fact":
        for label in data.get("labels", []):
            s.add(FactAssignment(fact_id=r.id, label_key=label, org=org, project=project, report=report))
    return r

from sqlalchemy import ForeignKey

class RecordLink(Base):
    """Relational integrity for persisted artifact, version, and evidence references."""
    __tablename__ = 'record_links'
    source_id: Mapped[str] = mapped_column(ForeignKey('records.id', ondelete='CASCADE'), primary_key=True)
    target_id: Mapped[str] = mapped_column(ForeignKey('records.id', ondelete='RESTRICT'), primary_key=True)
    relation: Mapped[str] = mapped_column(String(40), primary_key=True)
    __table_args__ = (Index("ix_record_links_target_relation", "target_id", "relation"),)

class FactAssignment(Base):
    __tablename__ = 'fact_label_assignments'
    fact_id: Mapped[str] = mapped_column(ForeignKey('records.id', ondelete='CASCADE'), primary_key=True)
    label_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    label_id: Mapped[str | None] = mapped_column(ForeignKey('records.id', ondelete='RESTRICT'), nullable=True)
    org: Mapped[str] = mapped_column(String(100))
    project: Mapped[str] = mapped_column(String(100))
    report: Mapped[str] = mapped_column(String(100))
    __table_args__ = (Index('ix_label_resolution', 'org','project','report','label_key'),)

class OutboxEvent(Base):
    __tablename__ = 'outbox_events'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    operation_key: Mapped[str] = mapped_column(String(200), unique=True)
    execution_id: Mapped[str] = mapped_column(ForeignKey('records.id', ondelete='RESTRICT'))
    decision_id: Mapped[str] = mapped_column(ForeignKey('records.id', ondelete='RESTRICT'))
    status: Mapped[str] = mapped_column(String(30), default='pending', index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
