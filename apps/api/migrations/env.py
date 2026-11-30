from alembic import context
from apps.api.db import engine, Base
try:
    import apps.api.integrations.vapi
    import apps.api.checkin_calls
except ModuleNotFoundError:
    pass
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
