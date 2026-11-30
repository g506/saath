import os
import tempfile

# Tests are isolated from persisted development data; TEST_DATABASE_URL may point
# to a disposable PostgreSQL database for the exact same integration tests.
os.environ['DATABASE_URL'] = os.getenv('TEST_DATABASE_URL', 'sqlite:///' + tempfile.mktemp(prefix='saath-test-', suffix='.db'))

# Tests invoke scheduler ticks explicitly with a mocked provider; never dial.
os.environ['IVR_SCHEDULER_ENABLED'] = 'false'
