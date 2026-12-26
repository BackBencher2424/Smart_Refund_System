"""Typed data contracts shared by the API, UI, MCP server and evaluation harness."""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Decision(str, Enum):
    APPROVE = "APPROVE"
    DENY = "DENY"
    INFO_NEEDED = "INFO_NEEDED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    ABSTAIN = "ABSTAIN"


class Mode(str, Enum):
    RETRIEVAL_ONLY = "retrieval_only"  # Mode 0: retrieval + deterministic rules, no generation
    RAG = "rag"                        # Mode 1: retrieval-augmented generation
    LLM_ONLY = "llm_only"              # Mode 2: model knowledge only (hallucination baseline)


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    retailer: str
    title: str
    section: str
    text: str
    source_url: str = ""
    windows: dict[str, int] = Field(default_factory=dict)


class RetrievedChunk(Chunk):
    score: float = 0.0


class GuardrailReport(BaseModel):
    flags: list[str] = Field(default_factory=list)
    blocked: bool = False
    forced_decision: Optional[Decision] = None
    message: str = ""
    redactions: int = 0


class TriageRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    mode: Mode = Mode.RAG
    model: Optional[str] = None
    retailer: Optional[str] = None  # restrict retrieval to one retailer
    top_k: Optional[int] = Field(default=None, ge=1, le=10)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    guardrails: Optional[bool] = None
    # Bring-your-own-key: used for this call only, never logged or returned.
    api_key: Optional[str] = Field(default=None, exclude=True, repr=False)


class TriageResult(BaseModel):
    decision: Decision
    rationale: str
    customer_message: str = ""
    missing_info: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)  # chunk_ids
    confidence: float = 0.5
    grounded: bool = False
    mode: Mode
    model: str
    retrieved: list[RetrievedChunk] = Field(default_factory=list)
    guardrails: GuardrailReport = Field(default_factory=GuardrailReport)
    latency_ms: int = 0
    cost_usd: Optional[float] = None
    raw_output: str = ""
    error: Optional[str] = None
