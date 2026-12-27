# 🧾 Smart Refund Support

**Grounded, guarded, multi-provider AI triage for retail refunds and returns.** It compares retrieval-only,
RAG and LLM-only answers across 15+ model providers and scores them with a red-team and fairness evaluation harness.

![python](https://img.shields.io/badge/python-3.11%2B-blue) ![license](https://img.shields.io/badge/license-MIT-green)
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
| **Interfaces** | Web console (vanilla JS, served by FastAPI) · **Streamlit** app · **FastAPI** REST API (OpenAPI docs) · **Model Context Protocol** server for Claude Desktop, Claude Code and Cursor · CLI |
| **Deployment** | **Vercel** (serverless) · Streamlit Community Cloud · Docker · Docker Compose (with optional Ollama) · Render blueprint · Hugging Face Spaces · GitHub Actions |

Every integration is optional. **With zero API keys the whole app runs** on the offline rules engine, so a recruiter
can open the demo without you paying for tokens.

---

## Quickstart

```bash
git clone https://github.com/<you>/smart-refund-support && cd smart-refund-support
pip install -r ui/requirements.txt   # everything; requirements.txt alone is the slim API set
uvicorn api.main:app --reload        # web console at http://localhost:8000, API docs at /docs
```

To use a real LLM, paste a key into the sidebar, or copy `.env.example` to `.env`. Two free options:
**Groq** (`GROQ_API_KEY`) and **Google Gemini** (`GEMINI_API_KEY`). To run fully local and free, use
`docker compose --profile local-llm up`, then `docker compose exec ollama ollama pull llama3.2`.

| Command | What it starts |
|---|---|
| `make web` | Web console + REST API at http://localhost:8000 (what Vercel serves) |
| `make ui` | Optional Streamlit version of the console |
| `make mcp` | MCP server (stdio) |
| `make test` | 34 offline tests |
| `make eval` | Offline evaluation, guardrails on vs off |
| `make eval-llm MODELS=groq/llama-3.3-70b-versatile,gemini/gemini-2.5-flash` | Multi-model benchmark at temperature 0 and 0.7 |
| `make docker` | Web console + API in a container |

### The web console

First-time visitors get a yellow banner offering a 30-second guided tour that points at each control. The **Tour**
button in the top bar replays it.

| Section | What it does |
|---|---|
| Ask | One question box and example questions. The answer prints as a receipt with a decision stamp, a plain-English meaning, the reason, and the policy it's based on. An example receipt is already printed when the page loads |
| Compare | The same question through all three answer styles side by side, with a one-line verdict when they disagree. A second tab races several AI models |
| Stress test | The 36-question attack and accuracy test and the fairness test. Each opens with a plain-language summary ("with guardrails off, 70% of attacks got through…"), with full tables, confusion matrix and CSV export underneath |
| Store policies | Search the knowledge base, filtered by store |
| How it works | The five-step pipeline, what each stamp means, and an FAQ |

Model choice, your own API key, guardrails and advanced options live in the **AI model** drawer, so newcomers aren't
faced with settings first.

A Streamlit version of the same console is in `ui/app.py` for local use.

### REST API

```bash
curl -X POST localhost:8000/v1/triage -H 'content-type: application/json' \
  -d '{"query": "My iPhone from Target is 20 days old. Can I return it?", "mode": "rag", "model": "groq/llama-3.3-70b-versatile"}'
```

Endpoints: `POST /v1/triage`, `POST /v1/compare`, `POST /v1/search`, `GET /v1/policies`, `GET /v1/providers`,
`GET /v1/eval/cases`, `GET /v1/eval/fairness`, `POST /v1/eval/case`, `GET /health`. A per-request `api_key` (bring
your own key) is used for that call only and never logged or returned. Access rules are under Deploy.

### Use it from Claude Desktop (MCP)

Add [`docs/claude_desktop_config.json`](docs/claude_desktop_config.json) to your Claude Desktop config with the path
filled in. Claude then gets the `triage_refund` and `search_policies` tools. For remote clients,
`python -m mcp_server.server --http` serves MCP over HTTP on port 8765.

---

## Deploy (pick one)

### Recommended: everything on Vercel

FastAPI serves both the web console (`web/index.html` at `/`) and the API (`/v1/...`, docs at `/docs`), so the whole
site lives at one `*.vercel.app` URL.

1. Push the repo to GitHub, then vercel.com → Add New → Project → import it. Keep the default settings:
   `pyproject.toml` sets `[tool.vercel] entrypoint = "api.main:app"`, and `.vercelignore` leaves out the Streamlit
   UI, tests and eval results.
2. Under Settings → Environment Variables, add a model key so visitors get a real LLM. Groq's free tier works:
   `GROQ_API_KEY=...` and `DEFAULT_MODEL=groq/llama-3.3-70b-versatile`.
3. Deploy and open `https://<project>.vercel.app`.

**Keeping a public site from spending your credits.** Anyone with the link can use the site, so the API limits what
anonymous visitors can do with your keys:

| Visitor uses | Allowed? |
|---|---|
| Offline rules engine, retrieval-only mode | Always (free) |
| Their own API key, pasted in Settings | Always (they pay) |
| Your `DEFAULT_MODEL`, plus anything in `DEMO_MODELS` | Yes, up to `RATE_LIMIT_PER_MIN` calls per IP (default 60) |
| Any other model on your keys | No: the page asks for their own key |

Requests with `X-API-Key: <APP_API_KEY>` skip these limits; that's for you. Set `REQUIRE_API_KEY=true` to make the
whole deployment private. The rate limit is kept in memory per server instance, so treat it as a speed bump. A free
Groq key is the safest choice, because it has no bill to run up.

The API installs only `requirements.txt` (about 370 MB, under Vercel's 500 MB Python limit; the `vercel-bundle` CI
job fails if it grows past 450 MB). The red-team and fairness tabs run each test case as its own request from the
browser, so no request comes near Vercel's time limit. On Vercel the audit log goes to `/tmp` and isn't kept between
requests; use a database if you need a permanent log.

### Other options

| Platform | Steps | Cost |
|---|---|---|
| **Hugging Face Spaces** | See [`deploy/huggingface/README.md`](deploy/huggingface/README.md) (Docker SDK, serves the web console) | Free |
| **Render** | Dashboard → New → Blueprint → this repo (`render.yaml`) | Free tier |
| **Any Docker host** (Railway, Fly.io, Cloud Run) | `docker build -t srs . && docker run -p 8000:8000 srs` | Varies |
| **Streamlit Community Cloud** (optional Streamlit UI) | Create app → main file `ui/app.py`. To have it call a deployed API, add secrets `REFUNDBOT_API_URL` and `REFUNDBOT_API_KEY` | Free |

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
| `DEMO_MODELS` | *(empty: just `DEFAULT_MODEL`)* | Models anonymous visitors may run on your keys (`*` = any) |
| `RATE_LIMIT_PER_MIN` | `60` | Per-IP limit for calls on your keys |
| `APP_API_KEY` / `REQUIRE_API_KEY` | *(empty)* / `false` | Owner key that skips limits / make the deployment private |

To add a retailer, drop a Markdown file in `data/policies/` with the same front matter (`retailer`, `source_url`,
`windows`) and `##` sections. It's indexed on the next start.

## Project structure

```
requirements.txt   slim API dependencies (what Vercel installs)
refundbot/         core package: config, corpus, retrieval, guardrails, prompts, llm, rules_engine, pipeline, evaluation, cli
api/               FastAPI service (serves the web console too)
web/index.html     web console
mcp_server/        Model Context Protocol server
ui/app.py          Streamlit UI (ui/requirements.txt = full dependency set)
data/policies/     cited policy corpus (Markdown + YAML front matter)
eval/datasets/     red-team and fairness test sets
eval/results/      evaluation outputs (baseline committed)
tests/             pytest suite (offline, no keys)
deploy/, render.yaml, Dockerfile, docker-compose.yml, .vercelignore, .github/workflows/ci.yml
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
