"""Isolate the test suite from the real application database and workspaces.

Import this module before ``smoke_test.main`` so the data directory is a
throwaway temp folder. Without it, API tests would write runs and settings into
the user's live ``backend/data/smoke-test.sqlite3``.
"""
import atexit
import os
import shutil
import tempfile

_TEST_DATA_DIR = tempfile.mkdtemp(prefix="smoke-test-tests-")
os.environ["SMOKE_TEST_DATA_DIR"] = _TEST_DATA_DIR
os.environ["SMOKE_TEST_WORKSPACE_DIR"] = os.path.join(_TEST_DATA_DIR, "workspaces")
atexit.register(shutil.rmtree, _TEST_DATA_DIR, ignore_errors=True)
