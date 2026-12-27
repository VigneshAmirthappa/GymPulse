"""add uploads

Remembers each saved file of members or payments, and which rows came from it.

Revision ID: 7a1c5e90b2d4
Revises: dcc3ce497b17
Create Date: 2026-12-27 22:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7a1c5e90b2d4'
down_revision: Union[str, None] = 'dcc3ce497b17'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('uploads',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('branch_id', sa.Integer(), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('row_count', sa.Integer(), nullable=False),
    sa.Column('members_before', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('members', 'payments')", name=op.f('ck_uploads_kind')),
    sa.ForeignKeyConstraint(['branch_id'], ['branches.id'], name=op.f('fk_uploads_branch_id_branches')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_uploads'))
    )
    op.create_index(op.f('ix_uploads_branch_id'), 'uploads', ['branch_id'], unique=False)
    for table in ('members', 'payments'):
        op.add_column(table, sa.Column('upload_id', sa.Integer(), nullable=True))
        op.create_index(op.f(f'ix_{table}_upload_id'), table, ['upload_id'], unique=False)
        op.create_foreign_key(op.f(f'fk_{table}_upload_id_uploads'), table, 'uploads', ['upload_id'], ['id'])


def downgrade() -> None:
    for table in ('payments', 'members'):
        op.drop_constraint(op.f(f'fk_{table}_upload_id_uploads'), table, type_='foreignkey')
        op.drop_index(op.f(f'ix_{table}_upload_id'), table_name=table)
        op.drop_column(table, 'upload_id')
    op.drop_index(op.f('ix_uploads_branch_id'), table_name='uploads')
    op.drop_table('uploads')
