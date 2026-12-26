from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_triage_endpoint():
    r = client.post("/v1/triage", json={"query": "I bought a TV at Best Buy 20 days ago", "mode": "retrieval_only"})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "DENY" and body["citations"]


def test_compare_endpoint():
    r = client.post("/v1/compare", json={"query": "Can I return this?", "model": "offline/rules"})
    assert set(r.json()) == {"retrieval_only", "rag", "llm_only"}


def test_api_key_never_echoed():
    r = client.post("/v1/triage", json={"query": "refund shoes 3 days ago", "mode": "retrieval_only",
                                        "api_key": "sk-should-not-leak"})
    assert "sk-should-not-leak" not in r.text


def test_providers_lists_many():
    assert len(client.get("/v1/providers").json()) >= 15


def test_root_serves_web_console():
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"] and "Smart Refund Support" in r.text


def test_v1_lists_endpoints():
    assert "/v1/eval/case" in client.get("/v1").json()["endpoints"]


def test_paid_model_without_key_is_refused(monkeypatch):
    monkeypatch.setenv("DEMO_MODELS", "")
    from refundbot.config import get_settings
    get_settings.cache_clear()
    r = client.post("/v1/triage", json={"query": "refund shoes", "mode": "rag", "model": "gpt-4o-mini"})
    assert r.status_code == 403 and "own API key" in r.json()["detail"]


def test_byok_and_offline_are_allowed():
    from unittest.mock import patch
    from refundbot.llm import LLMResponse
    fake = LLMResponse(text='{"decision": "APPROVE", "rationale": "ok"}', model="gpt-4o-mini")
    with patch("refundbot.pipeline.complete", return_value=fake):
        r = client.post("/v1/triage", json={"query": "refund shoes", "model": "gpt-4o-mini", "api_key": "sk-user"})
    assert r.status_code == 200 and r.json()["decision"] == "APPROVE"
    assert client.post("/v1/triage", json={"query": "refund shoes", "model": "offline/rules"}).status_code == 200


def test_rate_limit_on_shared_key(monkeypatch):
    from unittest.mock import patch
    from api import main
    from refundbot.config import get_settings
    from refundbot.llm import LLMResponse
    monkeypatch.setenv("DEMO_MODELS", "groq/llama-3.3-70b-versatile")
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "2")
    get_settings.cache_clear()
    main._hits.clear()
    fake = LLMResponse(text='{"decision": "APPROVE", "rationale": "ok"}', model="groq")
    body = {"query": "refund shoes", "model": "groq/llama-3.3-70b-versatile"}
    with patch("refundbot.pipeline.complete", return_value=fake):
        codes = [client.post("/v1/triage", json=body).status_code for _ in range(3)]
    get_settings.cache_clear()
    assert codes == [200, 200, 429]


def test_owner_key_bypasses_limits(monkeypatch):
    monkeypatch.setenv("APP_API_KEY", "owner-secret")
    monkeypatch.setenv("REQUIRE_API_KEY", "true")
    from refundbot.config import get_settings
    get_settings.cache_clear()
    assert client.post("/v1/triage", json={"query": "refund shoes"}).status_code == 401
    ok = client.post("/v1/triage", json={"query": "refund shoes", "model": "offline/rules"},
                     headers={"X-API-Key": "owner-secret"})
    get_settings.cache_clear()
    assert ok.status_code == 200


def test_eval_case_endpoint():
    cases = client.get("/v1/eval/cases").json()
    assert len(cases) == 36
    row = client.post("/v1/eval/case", json={"case_id": "G31", "mode": "retrieval_only"}).json()
    assert row["decision"] == "DENY" and row["lenient_correct"] is True
    assert client.post("/v1/eval/case", json={"case_id": "nope"}).status_code == 404


def test_policies_and_fairness_endpoints():
    assert len(client.get("/v1/policies").json()) > 30
    f = client.get("/v1/eval/fairness").json()
    assert "neutral" in f["personas"] and len(f["base_cases"]) == 6


def test_api_imports_without_ui_or_eval_deps():
    """The Vercel bundle has no Streamlit, pandas or scikit-learn — the API must not need them."""
    import subprocess
    import sys
    from pathlib import Path
    code = ("import sys; sys.modules.update({m: None for m in ['streamlit', 'pandas', 'sklearn', 'plotly', 'mcp']});"
            "import api.main")
    subprocess.run([sys.executable, "-c", code], check=True, cwd=str(Path(__file__).parent.parent))


def test_serverless_paths_are_writable():
    """On Vercel (VERCEL=1) the audit log and caches must default to /tmp, the only writable path."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    env = {k: v for k, v in os.environ.items() if k not in ("AUDIT_LOG", "CACHE_DIR", "CHROMA_DIR")}
    env["VERCEL"] = "1"
    out = subprocess.run([sys.executable, "-c", "from refundbot.config import get_settings as g; s = g();"
                          "print(s.audit_log); print(s.cache_dir); print(s.chroma_dir)"],
                         capture_output=True, text=True, check=True, env=env,
                         cwd=str(Path(__file__).parent.parent)).stdout.split()
    assert all(p.startswith("/tmp/") for p in out), out
