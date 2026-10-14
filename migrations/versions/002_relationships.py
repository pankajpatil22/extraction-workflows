"""Foreign-key provenance edges and indexed fact label assignments."""
from alembic import op
import sqlalchemy as sa
revision='002'
down_revision='001'

def upgrade():
    op.create_table('record_links',sa.Column('source_id',sa.String(36),sa.ForeignKey('records.id',ondelete='CASCADE'),primary_key=True),sa.Column('target_id',sa.String(36),sa.ForeignKey('records.id',ondelete='RESTRICT'),primary_key=True),sa.Column('relation',sa.String(40),primary_key=True))
    op.create_table('fact_label_assignments',sa.Column('fact_id',sa.String(36),sa.ForeignKey('records.id',ondelete='CASCADE'),primary_key=True),sa.Column('label_key',sa.String(200),primary_key=True),sa.Column('label_id',sa.String(36),sa.ForeignKey('records.id',ondelete='RESTRICT'),nullable=True),sa.Column('org',sa.String(100),nullable=False),sa.Column('project',sa.String(100),nullable=False),sa.Column('report',sa.String(100),nullable=False))
    op.create_index('ix_label_resolution','fact_label_assignments',['org','project','report','label_key'])
    records=sa.table('records',sa.column('id'),sa.column('kind'),sa.column('data',sa.JSON),sa.column('org'),sa.column('project'),sa.column('report'))
    assignments=sa.table('fact_label_assignments',sa.column('fact_id'),sa.column('label_key'),sa.column('org'),sa.column('project'),sa.column('report'))
    for r in op.get_bind().execute(sa.select(records).where(records.c.kind=='fact')).mappings():
        for label in r['data'].get('labels',[]):
            op.get_bind().execute(assignments.insert().values(fact_id=r['id'],label_key=label,org=r['org'],project=r['project'],report=r['report']))

def downgrade():
    op.drop_table('fact_label_assignments')
    op.drop_table('record_links')
