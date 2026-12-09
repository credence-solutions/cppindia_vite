"""staff_users.last_totp_step (TOTP replay protection)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-09 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('staff_users', sa.Column('last_totp_step', sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column('staff_users', 'last_totp_step')
