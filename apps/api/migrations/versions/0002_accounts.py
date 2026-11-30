"""Persistent accounts, expiring login sessions, and invitation expiry."""
from alembic import op
import sqlalchemy as sa
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('credentials', sa.Column('expires_at', sa.Integer(), nullable=True))
    op.create_table('accounts', sa.Column('id', sa.String(64), primary_key=True),
                    sa.Column('username', sa.String(64), nullable=False, unique=True),
                    sa.Column('display_name', sa.String(100), nullable=False),
                    sa.Column('password_hash', sa.String(256), nullable=False),
                    sa.Column('care_session_id', sa.String(64), sa.ForeignKey('care_sessions.id'), nullable=False, unique=True),
                    sa.Column('is_demo', sa.Boolean(), nullable=False))
    op.create_table('login_sessions', sa.Column('digest', sa.String(64), primary_key=True),
                    sa.Column('account_id', sa.String(64), sa.ForeignKey('accounts.id'), nullable=False),
                    sa.Column('expires_at', sa.Integer(), nullable=False))
    op.create_table('login_throttles', sa.Column('key', sa.String(64), primary_key=True),
                    sa.Column('attempts', sa.Integer(), nullable=False), sa.Column('window_until', sa.Integer(), nullable=False))

def downgrade():
    op.drop_table('login_throttles')
    op.drop_table('login_sessions')
    op.drop_table('accounts')
    op.drop_column('credentials', 'expires_at')
