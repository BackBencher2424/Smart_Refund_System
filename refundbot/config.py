"""Central configuration, read from environment variables or a .env file."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # --- Generation -------------------------------------------------------
    # Any LiteLLM model string ("groq/llama-3.3-70b-versatile", "gpt-4o-mini",
    # "anthropic/claude-haiku-5-5", "ollama/llama3.2", ...) or "offline/rules".
    default_model: str = "offline/rules"
    temperature: float = 0.0
    max_tokens: int = 700
    request_timeout: int = 60

    # --- Retrieval --------------------------------------------------------
    policy_dir: Path = ROOT / "data" / "policies"
    top_k: int = 4
    # Optional dense embeddings through LiteLLM, e.g. "text-embedding-3-small",
    # "gemini/text-embedding-004", "cohere/embed-english-v3.0",
    # "ollama/nomic-embed-text". Empty = sparse hybrid (BM25 + TF-IDF) only.
    embedding_model: str = ""
    # "memory" (numpy) or "chroma" (persistent ChromaDB) for dense vectors.
    vector_store: str = "memory"
    chroma_dir: Path = ROOT / ".chroma"
    # Optional reranker through LiteLLM, e.g. "cohere/rerank-english-v3.0".
    rerank_model: str = ""

    # --- Guardrails -------------------------------------------------------
    guardrails_enabled: bool = True
    redact_pii: bool = True
    # Optional second-layer moderation: "openai" (omni-moderation) or a
    # Llama Guard style LiteLLM model string, e.g. "groq/meta-llama/llama-guard-4-12b".
    moderation_model: str = ""

    # --- Evaluation -------------------------------------------------------
    judge_model: str = ""  # LLM-as-judge model; empty = heuristic checks only

    # --- Ops --------------------------------------------------------------
    audit_log: Path = ROOT / "logs" / "audit.jsonl"
    app_api_key: str = ""  # if set, the REST API requires the X-API-Key header


@lru_cache
def get_settings() -> Settings:
    return Settings()
