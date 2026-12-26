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
