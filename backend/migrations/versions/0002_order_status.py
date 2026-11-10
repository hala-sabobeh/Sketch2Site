"""order status

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def _has_status() -> bool:
    columns = sa.inspect(op.get_bind()).get_columns('site_orders')
    return any(column['name'] == 'status' for column in columns)


def upgrade() -> None:
    if _has_status():
        return
    with op.batch_alter_table('site_orders') as batch:
        batch.add_column(sa.Column('status', sa.String(length=16), nullable=False, server_default='new'))


def downgrade() -> None:
    if not _has_status():
        return
    with op.batch_alter_table('site_orders') as batch:
        batch.drop_column('status')
