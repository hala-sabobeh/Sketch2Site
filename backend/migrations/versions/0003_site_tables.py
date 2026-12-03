"""site tables and records

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if 'site_tables' not in existing:
        op.create_table(
            'site_tables',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('project_id', sa.String(length=32), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
            sa.Column('name', sa.String(length=40), nullable=False),
            sa.Column('title', sa.String(length=60), nullable=False),
            sa.Column('fields', sa.JSON(), nullable=False),
            sa.Column('rules', sa.JSON(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint('project_id', 'name'),
        )
        op.create_index('ix_site_tables_project_id', 'site_tables', ['project_id'])
    if 'site_records' not in existing:
        op.create_table(
            'site_records',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('project_id', sa.String(length=32), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
            sa.Column('table_id', sa.Integer(), sa.ForeignKey('site_tables.id', ondelete='CASCADE'), nullable=False),
            sa.Column('data', sa.JSON(), nullable=False),
            sa.Column('status', sa.String(length=16), nullable=False, server_default='new'),
            sa.Column('source', sa.String(length=8), nullable=False, server_default='owner'),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index('ix_site_records_project_id', 'site_records', ['project_id'])
        op.create_index('ix_site_records_table_id', 'site_records', ['table_id'])
        op.create_index('ix_site_records_created_at', 'site_records', ['created_at'])


def downgrade() -> None:
    op.drop_table('site_records')
    op.drop_table('site_tables')
