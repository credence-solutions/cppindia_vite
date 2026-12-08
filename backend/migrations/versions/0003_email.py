"""email

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08 10:49:10.079936
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('email_log',
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('template', sa.Text(), nullable=False),
    sa.Column('related_type', sa.Text(), nullable=True),
    sa.Column('related_id', sa.Text(), nullable=True),
    sa.Column('provider_message_id', sa.Text(), nullable=True),
    sa.Column('status', sa.Enum('queued', 'sent', 'failed', 'skipped_preference', 'skipped_suppressed', name='email_status'), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('announcement_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_email_log_announcement_id', 'email_log', ['announcement_id'], unique=False)
    op.create_index('ix_email_log_related', 'email_log', ['related_type', 'related_id'], unique=False)
    op.create_table('email_preferences',
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('announcements_opt_in', sa.Boolean(), nullable=False),
    sa.Column('suppressed', sa.Boolean(), nullable=False),
    sa.Column('suppressed_reason', sa.Enum('bounce', 'complaint', 'manual', name='suppressed_reason'), nullable=True),
    sa.Column('changed_via', sa.Enum('form', 'unsubscribe_link', 'one_click', 'admin', 'provider_webhook', name='changed_via'), nullable=False),
    sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )


def downgrade() -> None:
    op.drop_table('email_preferences')
    op.drop_index('ix_email_log_related', table_name='email_log')
    op.drop_index('ix_email_log_announcement_id', table_name='email_log')
    op.drop_table('email_log')
    bind = op.get_bind()
    for name in ('email_status', 'suppressed_reason', 'changed_via'):
        sa.Enum(name=name).drop(bind, checkfirst=True)
