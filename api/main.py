"""REST API — `uvicorn api.main:app --reload`, then open http://localhost:8000/docs"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from refundbot import __version__
from refundbot.config import get_settings
from refundbot.llm import default_model, init_observability, provider_status
from refundbot.pipeline import compare_modes, triage
from refundbot.retrieval import get_retriever
from refundbot.schemas import RetrievedChunk, TriageRequest, TriageResult

@asynccontextmanager
async def lifespan(_app):
    get_retriever()  # build the index once at startup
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


def require_key(x_api_key: Optional[str] = Header(default=None)):
    key = get_settings().app_api_key
    if key and x_api_key != key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__, "default_model": default_model(),
            "retriever": get_retriever().describe()}


@app.get("/v1/providers")
def providers():
    return provider_status()


@app.post("/v1/triage", response_model=TriageResult, dependencies=[Depends(require_key)])
def triage_endpoint(req: TriageRequest):
    return triage(req)


class CompareRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    model: Optional[str] = None
    retailer: Optional[str] = None


@app.post("/v1/compare", response_model=dict[str, TriageResult], dependencies=[Depends(require_key)])
def compare_endpoint(req: CompareRequest):
    """Run the same query through all three modes."""
    return compare_modes(req.query, req.model, req.retailer)


class SearchRequest(BaseModel):
    query: str
    k: int = Field(default=4, ge=1, le=10)
    retailer: Optional[str] = None


@app.post("/v1/search", response_model=list[RetrievedChunk], dependencies=[Depends(require_key)])
def search_endpoint(req: SearchRequest):
    return get_retriever().search(req.query, req.k, req.retailer)
