import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Keep tests offline and deterministic regardless of the developer's .env.
os.environ["DEFAULT_MODEL"] = "offline/rules"
os.environ["EMBEDDING_MODEL"] = ""
os.environ["RERANK_MODEL"] = ""
os.environ["MODERATION_MODEL"] = ""
os.environ["AUDIT_LOG"] = "/tmp/refundbot-test-audit.jsonl"

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_settings():
    """Tests that change env vars must not leak cached settings into other tests."""
    from refundbot.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
