"""Persistent outbound check-in plans and call snapshots."""
from alembic import op
import sqlalchemy as sa
revision='0003'
down_revision='0002'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('checkin_plans',sa.Column('session_id',sa.String(64),sa.ForeignKey('care_sessions.id'),primary_key=True),
                    sa.Column('config',sa.JSON(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('next_due_at',sa.Integer(),nullable=True))
    op.create_index('ix_checkin_plans_next_due_at','checkin_plans',['next_due_at'])
    op.create_table('checkin_calls',sa.Column('id',sa.String(64),primary_key=True),sa.Column('session_id',sa.String(64),sa.ForeignKey('care_sessions.id'),nullable=False),
                    sa.Column('slot_key',sa.String(180),nullable=False),sa.Column('nonce',sa.String(80),nullable=False,unique=True),
                    sa.Column('provider_call_id',sa.String(80),nullable=True,unique=True),sa.Column('status',sa.String(32),nullable=False),
                    sa.Column('mode',sa.String(16),nullable=False),sa.Column('planned_at',sa.Integer(),nullable=False),sa.Column('created_at',sa.Integer(),nullable=False),
                    sa.Column('updated_at',sa.Integer(),nullable=False),sa.Column('state',sa.JSON(),nullable=False),sa.UniqueConstraint('session_id','slot_key',name='uq_checkin_slot'))
    op.create_index('ix_checkin_calls_session_id','checkin_calls',['session_id'])

def downgrade():
    op.drop_table('checkin_calls')
    op.drop_table('checkin_plans')
