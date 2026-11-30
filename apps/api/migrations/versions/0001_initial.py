"""Initial care sessions, scoped role credentials, and Vapi binding challenges.

Revision ID: 0001
"""
from alembic import op
import sqlalchemy as sa
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('care_sessions', sa.Column('id', sa.String(64), primary_key=True), sa.Column('state', sa.JSON(), nullable=False))
    op.create_table('credentials', sa.Column('digest', sa.String(64), primary_key=True), sa.Column('session_id', sa.String(64), sa.ForeignKey('care_sessions.id'), nullable=False), sa.Column('role', sa.String(20), nullable=False))
    op.create_table('voice_challenges', sa.Column('nonce', sa.String(80), primary_key=True), sa.Column('session_id', sa.String(64), sa.ForeignKey('care_sessions.id'), nullable=False), sa.Column('expires_at', sa.Integer(), nullable=False), sa.Column('call_id', sa.String(80), nullable=True, unique=True))

def downgrade():
    op.drop_table('voice_challenges')
    op.drop_table('credentials')
    op.drop_table('care_sessions')
