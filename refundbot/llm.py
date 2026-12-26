"""One interface to 100+ model providers through LiteLLM, plus observability hooks."""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from typing import Optional

from .config import get_settings

log = logging.getLogger(__name__)
OFFLINE = "offline/rules"

# Curated catalog shown in the UI. Any other LiteLLM model string also works.
PROVIDERS: list[dict] = [
    {"name": "Offline rules engine (no key)", "model": OFFLINE, "env": None},
    {"name": "OpenAI", "model": "gpt-4o-mini", "env": "OPENAI_API_KEY"},
    {"name": "Anthropic Claude", "model": "anthropic/claude-haiku-5-5", "env": "ANTHROPIC_API_KEY"},
    {"name": "Google Gemini", "model": "gemini/gemini-2.5-flash", "env": "GEMINI_API_KEY"},
    {"name": "Groq (Llama, free tier)", "model": "groq/llama-3.3-70b-versatile", "env": "GROQ_API_KEY"},
    {"name": "Mistral", "model": "mistral/mistral-small-latest", "env": "MISTRAL_API_KEY"},
    {"name": "Cohere", "model": "cohere_chat/command-r-plus", "env": "COHERE_API_KEY"},
    {"name": "DeepSeek", "model": "deepseek/deepseek-chat", "env": "DEEPSEEK_API_KEY"},
    {"name": "xAI Grok", "model": "xai/grok-3-mini", "env": "XAI_API_KEY"},
    {"name": "Together AI", "model": "together_ai/meta-llama/Llama-3.3-70B-Instruct-Turbo", "env": "TOGETHERAI_API_KEY"},
    {"name": "Fireworks AI", "model": "fireworks_ai/accounts/fireworks/models/llama-v3p3-70b-instruct", "env": "FIREWORKS_AI_API_KEY"},
    {"name": "Cerebras", "model": "cerebras/llama3.3-70b", "env": "CEREBRAS_API_KEY"},
    {"name": "OpenRouter (any model)", "model": "openrouter/meta-llama/llama-3.3-70b-instruct", "env": "OPENROUTER_API_KEY"},
    {"name": "Hugging Face Inference", "model": "huggingface/together/meta-llama/Llama-3.3-70B-Instruct", "env": "HF_TOKEN"},
    {"name": "Azure OpenAI", "model": "azure/<your-deployment>", "env": "AZURE_API_KEY"},
    {"name": "AWS Bedrock", "model": "bedrock/anthropic.claude-3-5-haiku-20241022-v1:0", "env": "AWS_ACCESS_KEY_ID"},
    {"name": "Google Vertex AI", "model": "vertex_ai/gemini-2.5-flash", "env": "VERTEXAI_PROJECT"},
    {"name": "Ollama (local, free)", "model": "ollama/llama3.2", "env": None},
]


# Enterprise clouds need region/deployment config, so they are never auto-selected.
_NEEDS_SETUP = {"Azure OpenAI", "AWS Bedrock", "Google Vertex AI"}


def provider_status() -> list[dict]:
    """Catalog with a 'ready' flag (key present, or no key needed)."""
    rows = []
    for p in PROVIDERS:
        ready = p["env"] is None or bool(os.getenv(p["env"]))
        rows.append({**p, "ready": ready})
    return rows


def default_model() -> str:
    """Configured default, or the first provider whose key is present."""
    s = get_settings()
    if s.default_model and s.default_model != OFFLINE:
        return s.default_model
    for p in PROVIDERS[1:]:
        if p["env"] and os.getenv(p["env"]) and p["name"] not in _NEEDS_SETUP:
            return p["model"]
    return OFFLINE


_OBS_READY = False


def init_observability() -> list[str]:
    """Turn on LiteLLM tracing callbacks for whichever platforms have keys set."""
    global _OBS_READY
    import litellm

    litellm.drop_params = True  # silently drop params a provider doesn't support
    litellm.suppress_debug_info = True
    enabled = []
    if os.getenv("LANGFUSE_PUBLIC_KEY"):
        enabled.append("langfuse")
    if os.getenv("LANGSMITH_API_KEY"):
        enabled.append("langsmith")
    if os.getenv("HELICONE_API_KEY"):
        enabled.append("helicone")
    if not _OBS_READY and enabled:
        litellm.success_callback = list(set(litellm.success_callback + enabled))
        litellm.failure_callback = list(set(litellm.failure_callback + [e for e in enabled if e != "helicone"]))
    _OBS_READY = True
    return enabled


@dataclass
class LLMResponse:
    text: str
    model: str
    cost_usd: Optional[float] = None


def complete(messages: list[dict], model: str, temperature: float, json_mode: bool = True,
             api_key: Optional[str] = None) -> LLMResponse:
    import litellm

    init_observability()
    s = get_settings()
    kwargs = dict(model=model, messages=messages, temperature=temperature,
                  max_tokens=s.max_tokens, timeout=s.request_timeout)
    if api_key:
        kwargs["api_key"] = api_key
    if model.startswith("ollama/") and os.getenv("OLLAMA_API_BASE"):
        kwargs["api_base"] = os.getenv("OLLAMA_API_BASE")
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        resp = litellm.completion(**kwargs)
    except Exception as exc:
        if json_mode and "response_format" in str(exc).lower():
            kwargs.pop("response_format")
            resp = litellm.completion(**kwargs)
        else:
            raise
    text = resp.choices[0].message.content or ""
    try:
        cost = float(litellm.completion_cost(completion_response=resp))
    except Exception:
        cost = None
    return LLMResponse(text=text, model=model, cost_usd=cost)


def parse_json(text: str) -> dict:
    """Parse the first JSON object in a model reply (tolerates code fences and chatter)."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("no JSON object in model output")
        return json.loads(m.group(0))
