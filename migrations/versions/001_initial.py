"""Scoped versioned metadata and immutable audit records."""
from alembic import op
import sqlalchemy as sa
revision = "001"
down_revision = None

def upgrade():
    op.create_table("records", sa.Column("id", sa.String(36), primary_key=True), sa.Column("kind", sa.String(40), nullable=False), sa.Column("org", sa.String(100), nullable=False), sa.Column("project", sa.String(100), nullable=False), sa.Column("report", sa.String(100), nullable=False), sa.Column("key", sa.String(200), nullable=False), sa.Column("version", sa.Integer(), nullable=False), sa.Column("status", sa.String(40), nullable=False), sa.Column("data", sa.JSON(), nullable=False), sa.Column("created", sa.DateTime(timezone=True), nullable=False), sa.Column("updated", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("kind", "org", "project", "report", "key", "version"))
    op.create_index("ix_scope_kind", "records", ["org", "project", "report", "kind"])

def downgrade():
    op.drop_table("records")
