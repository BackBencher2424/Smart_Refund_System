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
