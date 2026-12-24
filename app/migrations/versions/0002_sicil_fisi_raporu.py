"""Başvurulara sicil fişi ön kontrol raporu sütunu

Sürüm: 0002
Önceki: 0001
Tarih: 2026-12-25 01:56:20.157126
"""
import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('applications', schema=None) as batch_op:
        batch_op.add_column(sa.Column('record_sheet_report', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('applications', schema=None) as batch_op:
        batch_op.drop_column('record_sheet_report')
