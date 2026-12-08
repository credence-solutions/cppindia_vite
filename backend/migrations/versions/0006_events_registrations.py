"""events and registrations

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-08 16:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('events',
    sa.Column('id', sa.Text(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('registration_opens_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('registration_closes_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('registration_enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('capacity', sa.Integer(), nullable=True),
    sa.Column('join_url', sa.Text(), nullable=True),
    sa.Column('location_text', sa.Text(), server_default='Online', nullable=False),
    sa.Column('archived_confirmed_count', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('registrations',
    sa.Column('event_id', sa.Text(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('organisation', sa.Text(), nullable=True),
    sa.Column('experience_level', sa.Enum('student', 'beginner', 'intermediate', 'advanced', name='experience_level'), nullable=True),
    sa.Column('heard_from', sa.Text(), nullable=True),
    sa.Column('status', sa.Enum('pending_verification', 'confirmed', 'cancelled', name='registration_status'), nullable=False),
    sa.Column('coc_accepted_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('recording_consent', sa.Boolean(), nullable=False),
    sa.Column('announcements_opt_in_requested', sa.Boolean(), nullable=False),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('submit_ip', postgresql.INET(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_registration_event_email', 'registrations', ['event_id', 'email'], unique=True, postgresql_where=sa.text("status <> 'cancelled'"))


def downgrade() -> None:
    op.drop_index('uq_registration_event_email', table_name='registrations', postgresql_where=sa.text("status <> 'cancelled'"))
    op.drop_table('registrations')
    op.drop_table('events')
    bind = op.get_bind()
    for name in ('experience_level', 'registration_status'):
        sa.Enum(name=name).drop(bind, checkfirst=True)
