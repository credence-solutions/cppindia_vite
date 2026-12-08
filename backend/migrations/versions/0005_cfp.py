"""cfp

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-08 14:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('cfp_calls',
    sa.Column('slug', sa.Text(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('opens_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closes_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('is_enabled', sa.Boolean(), nullable=False),
    sa.Column('max_per_email', sa.Integer(), server_default='3', nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('slug')
    )
    op.create_table('proposals',
    sa.Column('cfp_call_id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('speaker_name', sa.Text(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('abstract', sa.Text(), nullable=False),
    sa.Column('format', sa.Enum('talk_60', 'talk_30', 'lightning', 'workshop', name='proposal_format'), nullable=False),
    sa.Column('level', sa.Enum('beginner', 'intermediate', 'advanced', name='proposal_level'), nullable=False),
    sa.Column('bio', sa.Text(), nullable=False),
    sa.Column('co_speakers', sa.Text(), nullable=True),
    sa.Column('previous_talks_url', sa.Text(), nullable=True),
    sa.Column('topics', postgresql.ARRAY(sa.Text()), nullable=False),
    sa.Column('status', sa.Enum('pending_verification', 'submitted', 'accepted', 'rejected', 'maybe', 'withdrawn', name='proposal_status'), nullable=False),
    sa.Column('decision_notified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('coc_accepted_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('recording_consent', sa.Boolean(), nullable=False),
    sa.Column('announcements_opt_in_requested', sa.Boolean(), nullable=False),
    sa.Column('submit_ip', postgresql.INET(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['cfp_call_id'], ['cfp_calls.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_proposals_cfp_call_id_email', 'proposals', ['cfp_call_id', 'email'], unique=False)
    op.create_table('proposal_notes',
    sa.Column('proposal_id', sa.Uuid(), nullable=False),
    sa.Column('staff_user_id', sa.Uuid(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['proposal_id'], ['proposals.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['staff_user_id'], ['staff_users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    op.drop_table('proposal_notes')
    op.drop_index('ix_proposals_cfp_call_id_email', table_name='proposals')
    op.drop_table('proposals')
    op.drop_table('cfp_calls')
    bind = op.get_bind()
    for name in ('proposal_format', 'proposal_level', 'proposal_status'):
        sa.Enum(name=name).drop(bind, checkfirst=True)
