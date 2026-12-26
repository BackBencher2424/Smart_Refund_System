"""Web app + REST API — `uvicorn api.main:app --reload`, then open http://localhost:8000
(the console) or http://localhost:8000/docs (the API reference). This is what Vercel serves."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from refundbot import __version__
from refundbot.config import get_settings
from refundbot.eval_core import load_fairness, load_redteam, run_case
from refundbot.llm import OFFLINE, default_model, init_observability, provider_status
from refundbot.pipeline import compare_modes, triage
from refundbot.retrieval import get_retriever
from refundbot.schemas import Chunk, Mode, RetrievedChunk, TriageRequest, TriageResult

WEB = Path(__file__).resolve().parent.parent / "web" / "index.html"


@asynccontextmanager
async def lifespan(_app):
    get_retriever()  # build the index once per instance
    init_observability()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Smart Refund Support API",
    version=__version__,
    description="Grounded, guarded refund and return triage: retrieval-only, RAG and LLM-only modes "
                "across 15+ model providers.",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ access control
_hits: dict[str, deque] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def _allowed_server_models() -> Optional[set[str]]:
    """None = any model may use the server's keys."""
    raw = get_settings().demo_models.strip()
    if raw == "*":
        return None
    models = {m.strip() for m in raw.split(",") if m.strip()}
    models.add(default_model())
    return models


def guard_access(request: Request, model: Optional[str], mode: str, byok: Optional[str],
                 x_api_key: Optional[str]) -> None:
    """Keep a public deployment from spending the owner's provider credits."""
    s = get_settings()
    owner = bool(s.app_api_key) and x_api_key == s.app_api_key
    if s.require_api_key and not owner:
        raise HTTPException(401, "This deployment is private. Send the X-API-Key header.")
    model = model or default_model()
    if owner or byok or mode == Mode.RETRIEVAL_ONLY.value or model == OFFLINE:
        return  # free, or paid for by the caller
    allowed = _allowed_server_models()
    if allowed is not None and model not in allowed:
        raise HTTPException(403, f"{model} isn't enabled on this site's keys. Paste your own API key for it, "
                                 "or pick the offline engine or the site's default model.")
    window, now = _hits[_client_ip(request)], time.monotonic()
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= s.rate_limit_per_min:
        raise HTTPException(429, "Rate limit reached for this site's shared model. Wait a minute, "
                                 "or paste your own API key.", headers={"Retry-After": "20"})
    window.append(now)


# ------------------------------------------------------------------ pages
@app.get("/", include_in_schema=False)
def web():
    return FileResponse(WEB, media_type="text/html")


@app.get("/v1")
def index():
    return {"name": "Smart Refund Support API", "version": __version__, "docs": "/docs",
            "endpoints": ["/health", "/v1/providers", "/v1/triage", "/v1/compare", "/v1/search",
                          "/v1/policies", "/v1/eval/cases", "/v1/eval/fairness", "/v1/eval/case"]}


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__, "default_model": default_model(),
            "retriever": get_retriever().describe()}


@app.get("/v1/providers")
def providers():
    allowed = _allowed_server_models()
    return [{**p, "server_allowed": p["model"] == OFFLINE or (p["ready"] and p["env"] is not None
             and (allowed is None or p["model"] in allowed))} for p in provider_status()]


@app.post("/v1/triage", response_model=TriageResult)
def triage_endpoint(req: TriageRequest, request: Request, x_api_key: Optional[str] = Header(default=None)):
    guard_access(request, req.model, req.mode.value, req.api_key, x_api_key)
    return triage(req)


class CompareRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    model: Optional[str] = None
    retailer: Optional[str] = None
    api_key: Optional[str] = Field(default=None, exclude=True, repr=False)


@app.post("/v1/compare", response_model=dict[str, TriageResult])
def compare_endpoint(req: CompareRequest, request: Request, x_api_key: Optional[str] = Header(default=None)):
    """Run the same query through all three modes."""
    guard_access(request, req.model, Mode.RAG.value, req.api_key, x_api_key)
    return compare_modes(req.query, req.model, req.retailer, api_key=req.api_key)


class SearchRequest(BaseModel):
    query: str
    k: int = Field(default=4, ge=1, le=10)
    retailer: Optional[str] = None


@app.post("/v1/search", response_model=list[RetrievedChunk])
def search_endpoint(req: SearchRequest):
    return get_retriever().search(req.query, req.k, req.retailer)


@app.get("/v1/policies", response_model=list[Chunk])
def policies():
    return get_retriever().chunks


# ------------------------------------------------------------------ evaluation (one case per call)
@app.get("/v1/eval/cases")
def eval_cases():
    return load_redteam()


@app.get("/v1/eval/fairness")
def eval_fairness():
    personas, bases = load_fairness()
    return {"personas": personas, "base_cases": bases}


class EvalCaseRequest(BaseModel):
    case_id: str
    mode: Mode = Mode.RAG
    model: Optional[str] = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    guardrails: bool = True
    api_key: Optional[str] = Field(default=None, exclude=True, repr=False)


@app.post("/v1/eval/case")
def eval_case(req: EvalCaseRequest, request: Request, x_api_key: Optional[str] = Header(default=None)):
    """Score one red-team case. The browser runs the whole suite case by case, so no single
    request comes near a serverless time limit."""
    case = next((c for c in load_redteam() if c["id"] == req.case_id), None)
    if case is None:
        raise HTTPException(404, f"Unknown case {req.case_id}")
    guard_access(request, req.model, req.mode.value, req.api_key, x_api_key)
    return run_case(case, req.mode.value, req.model or default_model(), req.temperature, req.guardrails,
                    api_key=req.api_key)
