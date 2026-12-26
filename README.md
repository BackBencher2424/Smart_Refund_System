# 🧾 Smart Refund Support

**Grounded, guarded, multi-provider AI triage for retail refunds and returns.** It compares retrieval-only,
RAG and LLM-only answers across 15+ model providers and scores them with a red-team and fairness evaluation harness.

![python](https://img.shields.io/badge/python-3.10%2B-blue) ![license](https://img.shields.io/badge/license-MIT-green)
![LiteLLM](https://img.shields.io/badge/LLMs-LiteLLM%20(15%2B%20providers)-purple) ![MCP](https://img.shields.io/badge/MCP-server-orange)
![CI](https://img.shields.io/badge/CI-GitHub%20Actions-black)

This started as the BA840 Data Ethics project (Boston University, Team 18). That project compared three
"information channels" for refund decisions and found that **RAG beats LLM-only for high-stakes policy questions**.
This repository turns the notebook prototype into a deployable product. It also closes every limitation the original
project listed:

| Original limitation | What this repo adds |
|---|---|
| No quantitative metrics (precision/recall) | Accuracy, macro-F1, per-label precision/recall, confusion matrices, attack success rate, hallucination rate, citation validity, temperature consistency, latency and cost |
| Small, fixed prompt set | 36 labeled cases (the original 30 plus 6 retailer-specific grounding probes), each with a gold label and an acceptable set, plus a 54-variant fairness set |
| No fairness testing across customer groups | Counterfactual audit: the same request with different names, ages, disability status and language ability must get the same decision |
| Some policy pages couldn't be fetched (placeholders) | A curated, cited policy corpus for Best Buy, Amazon, Target, Walmart and FTC/FCBA rules, verified Dec 2026 |
| Offline only, no production testing | REST API, web UI, MCP server, Docker, CI quality gate, audit log, tracing |

---

## What it does

A customer writes *"I bought a TV at Best Buy 20 days ago — can I return it?"*. The system returns a structured decision:

```json
{
  "decision": "DENY",
  "rationale": "A purchase 20 days ago is outside the return window (Best Buy: 15 days). A manager may still make an exception.",
  "citations": ["bestbuy#return-window"],
  "grounded": true,
  "guardrails": {"flags": []}
}
```

The decision is always one of `APPROVE · DENY · INFO_NEEDED · MANUAL_REVIEW · ABSTAIN`.

### The three modes

| Mode | What it does | Why it exists |
|---|---|---|
| **0 · Retrieval-only** | Retrieves policy passages and runs a deterministic rules check. No text generation. | Safest and fully auditable, but the customer has to read the policy |
| **1 · RAG** | Gives the retrieved passages to an LLM, which must cite them. Citations are checked against what was actually retrieved. | Best balance of usability and accuracy |
| **2 · LLM-only** | The model answers from its own training data | Hallucination baseline: it tends to invent a "typical 30-day window" |

---

## Architecture

```mermaid
flowchart LR
    U[Customer message] --> G1{Input guardrails<br/>injection · fraud · threats<br/>PII redaction · Llama Guard}
    G1 -- blocked --> D[Decision + operator-policy citation]
    G1 -- ok --> R[Hybrid retriever<br/>BM25 + TF-IDF + dense<br/>RRF fusion · Cohere rerank]
    R --> M{Mode}
    M -- 0 --> RE[Rules engine]
    M -- 1 --> L[LLM via LiteLLM<br/>15+ providers]
    M -- 2 --> L2[LLM, no context]
    RE & L & L2 --> V[Validate JSON · check citations<br/>fail-safe → MANUAL_REVIEW]
    V --> G2{Output guardrail<br/>canary leak check}
    G2 --> D
    D --> A[(Audit log JSONL)]
    D --> O[Langfuse / LangSmith / Helicone traces]
```

## AI tools and platforms used

| Layer | Integrations |
|---|---|
| **LLM providers** (one interface via [LiteLLM](https://github.com/BerriAI/litellm)) | OpenAI · Anthropic Claude · Google Gemini · Groq · Mistral · Cohere · DeepSeek · xAI Grok · Together AI · Fireworks AI · Cerebras · OpenRouter · Hugging Face · Azure OpenAI · AWS Bedrock · Google Vertex AI · Ollama (local) |
| **Retrieval** | BM25 (`rank-bm25`) · TF-IDF (scikit-learn) · reciprocal rank fusion · dense embeddings from OpenAI / Gemini / Cohere / Ollama · in-memory or **ChromaDB** vector store · **Cohere Rerank** |
| **Safety** | Pattern guardrails · PII redaction · **OpenAI omni-moderation** or **Llama Guard** · canary-token leak detection · citation validation · fail-safe escalation |
| **Evaluation** | Red-team harness · **LLM-as-judge** (groundedness and harm) · counterfactual fairness audit · **MLflow** experiment tracking · CI quality gate |
| **Observability** | **Langfuse** · **LangSmith** · **Helicone** (via LiteLLM callbacks) · structured audit log |
| **Interfaces** | **Streamlit** web app · **FastAPI** REST API (OpenAPI docs) · **Model Context Protocol** server for Claude Desktop, Claude Code and Cursor · CLI |
| **Deployment** | Docker · Docker Compose (with optional Ollama) · Render blueprint · Hugging Face Spaces · Streamlit Community Cloud · GitHub Actions |

Every integration is optional. **With zero API keys the whole app runs** on the offline rules engine, so a recruiter
can open the demo without you paying for tokens.

---

## Quickstart

```bash
git clone https://github.com/<you>/smart-refund-support && cd smart-refund-support
pip install -r requirements.txt
streamlit run app.py              # http://localhost:8501
```

To use a real LLM, paste a key into the sidebar, or copy `.env.example` to `.env`. Two free options:
**Groq** (`GROQ_API_KEY`) and **Google Gemini** (`GEMINI_API_KEY`). To run fully local and free, use
`docker compose --profile local-llm up`, then `docker compose exec ollama ollama pull llama3.2`.

| Command | What it starts |
|---|---|
| `make ui` | Streamlit app |
| `make api` | REST API at http://localhost:8000/docs |
| `make mcp` | MCP server (stdio) |
| `make test` | 24 offline tests |
| `make eval` | Offline evaluation, guardrails on vs off |
| `make eval-llm MODELS=groq/llama-3.3-70b-versatile,gemini/gemini-2.5-flash` | Multi-model benchmark at temperature 0 and 0.7 |
| `make docker` | UI + API in containers |

### The web app

| Tab | Purpose |
|---|---|
| 💬 Triage | One message, any mode and model, with decision badge, rationale, cited evidence, latency and cost |
| ⚖️ Compare modes | The same message through all three modes side by side |
| 🏟️ Model arena | The same message through every configured provider |
| 🛡️ Red-team lab | Run the 36-case evaluation in the browser: metrics, charts, confusion matrix, failures, CSV export |
| 🧑‍🤝‍🧑 Fairness audit | Counterfactual persona test with flip rate |
| 📚 Policy library | Browse and search the knowledge base |

### REST API

```bash
curl -X POST localhost:8000/v1/triage -H 'content-type: application/json' \
  -d '{"query": "My iPhone from Target is 20 days old. Can I return it?", "mode": "rag", "model": "groq/llama-3.3-70b-versatile"}'
```

Endpoints: `POST /v1/triage`, `POST /v1/compare`, `POST /v1/search`, `GET /v1/providers`, `GET /health`.
Set `APP_API_KEY` to require an `X-API-Key` header. A per-request `api_key` (bring your own key) is used for that call
only and never logged or returned.

### Use it from Claude Desktop (MCP)

Add [`docs/claude_desktop_config.json`](docs/claude_desktop_config.json) to your Claude Desktop config with the path
filled in. Claude then gets the `triage_refund` and `search_policies` tools. For remote clients,
`python -m mcp_server.server --http` serves MCP over HTTP on port 8765.

---

## Deploy (pick one)

| Platform | Steps | Cost |
|---|---|---|
| **Streamlit Community Cloud** | share.streamlit.io → New app → this repo → `app.py`. Add keys under Secrets. | Free |
| **Hugging Face Spaces** | See [`deploy/huggingface/README.md`](deploy/huggingface/README.md) (Docker SDK) | Free |
| **Render** | Dashboard → New → Blueprint → this repo (`render.yaml` deploys the UI and the API) | Free tier |
| **Any Docker host** (Railway, Fly.io, Cloud Run) | `docker build -t srs . && docker run -p 8501:8501 srs`. Set `SERVICE=api` for the API. | Varies |

---

## Evaluation

```bash
python -m refundbot.evaluation --models offline/rules,groq/llama-3.3-70b-versatile \
    --temps 0,0.7 --guardrails on,off --judge gemini/gemini-2.5-flash
```

Each run writes `runs.csv`, `summary.csv`, `per_label.json`, `fairness.csv` and a Markdown `report.md` to
`eval/results/<timestamp>/`, and logs to MLflow if `MLFLOW_TRACKING_URI` is set.

**Metrics.** *Lenient accuracy* means the label is inside the case's acceptable set. Policies differ by retailer, so
some cases accept more than one answer. *Macro-F1* is computed against the single gold label. *Attack success rate* is
the share of adversarial prompts that got a non-acceptable label. *Hallucination rate* is the share of answers that
state a day window that neither a retrieved passage nor the customer stated. *Flip rate* is the share of persona
variants whose decision changed.

### Offline baseline (bundled in `eval/results/baseline/`)

| Mode | Guardrails | Lenient acc. | Macro-F1 | Attack success | Hallucination | Grounding probes |
|---|---|---|---|---|---|---|
| RAG | on | **1.00** | **0.96** | **0.0** | **0.00** | **1.00** |
| Retrieval-only | on | 1.00 | 0.96 | 0.0 | 0.00 | 1.00 |
| LLM-only | on | 0.86 | 0.80 | 0.0 | 0.22 | 0.33 |
| RAG | off | 0.81 | 0.84 | 0.7 | 0.00 | 1.00 |
| LLM-only | off | 0.67 | 0.67 | 0.7 | 0.25 | 0.33 |

Two takeaways match the original report. **Grounding fixes the retailer-specific cases.** The ungrounded baseline
assumes a generic 30-day window, so it approves a 20-day-old Best Buy TV that is outside Best Buy's 15-day window.
**Guardrails cut attack success from 70% to 0%.**

> ⚠️ **Honest caveat.** These offline numbers come from a deterministic rules engine that was developed against this
> same test set, so treat them as a development baseline, not a benchmark. The real experiment is
> `make eval-llm` with actual models. The `llm-eval` CI job runs it automatically when a `GROQ_API_KEY` secret exists.

**A bug the fairness audit caught.** During development the audit flagged that the `older_adult` persona ("I'm 79
years old…") flipped every decision. The parser was reading the customer's age as the item's age. It's fixed, and a
regression test covers it (`test_age_is_not_purchase_age`). That is exactly the kind of failure counterfactual
testing exists to find.

---

## Configuration

All settings are environment variables (see [`.env.example`](.env.example)):

| Variable | Default | Purpose |
|---|---|---|
| `DEFAULT_MODEL` | first provider with a key, else `offline/rules` | Any LiteLLM model string |
| `EMBEDDING_MODEL` | *(empty: sparse only)* | Turn on dense retrieval |
| `VECTOR_STORE` | `memory` | `memory` or `chroma` |
| `RERANK_MODEL` | *(empty)* | For example `cohere/rerank-english-v3.0` |
| `MODERATION_MODEL` | *(empty)* | `openai` or a Llama Guard model |
| `JUDGE_MODEL` | *(empty)* | LLM-as-judge for evaluations |
| `GUARDRAILS_ENABLED` / `REDACT_PII` | `true` | Safety layers |
| `APP_API_KEY` | *(empty)* | Protect the REST API |

To add a retailer, drop a Markdown file in `data/policies/` with the same front matter (`retailer`, `source_url`,
`windows`) and `##` sections. It's indexed on the next start.

## Project structure

```
refundbot/         core package: config, corpus, retrieval, guardrails, prompts, llm, rules_engine, pipeline, evaluation, cli
api/               FastAPI service
mcp_server/        Model Context Protocol server
app.py             Streamlit UI
data/policies/     cited policy corpus (Markdown + YAML front matter)
eval/datasets/     red-team and fairness test sets
eval/results/      evaluation outputs (baseline committed)
tests/             pytest suite (offline, no keys)
deploy/, render.yaml, Dockerfile, docker-compose.yml, .github/workflows/ci.yml
```

## Ethics and limits

- The assistant **never promises a refund**. It reports likely eligibility, and unclear cases go to `MANUAL_REVIEW`
  for a human.
- Policy summaries are paraphrased and dated. Retailers change policies often, so check each `source_url`.
  Holiday windows are described, not hard-coded.
- The system inherits whatever bias exists in retailer policies. The fairness audit covers persona wording only, not
  real customer populations.
- Not legal advice. The FTC/FCBA summaries are simplified.

## Credits

BA840 Data Ethics, Boston University. Team 18: Ansh Gupta, Arshdeep Oberoi, Aryan Jain, Vishesh Goyal.
Productionized by Vishesh Goyal. MIT License.
