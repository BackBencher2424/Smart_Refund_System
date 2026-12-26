.PHONY: install web ui api mcp test eval eval-llm docker

install:
	pip install -r ui/requirements.txt

ui:
	streamlit run ui/app.py

web:                  ## web console + API at http://localhost:8000 (what Vercel serves)
	uvicorn api.main:app --reload --port 8000

api: web

mcp:
	python -m mcp_server.server

test:
	pytest -q

eval:                 ## offline baseline, guardrails on vs off
	python -m refundbot.evaluation --guardrails on,off

eval-llm:             ## e.g. make eval-llm MODELS=groq/llama-3.3-70b-versatile,gemini/gemini-2.5-flash
	python -m refundbot.evaluation --models $(MODELS) --temps 0,0.7 --guardrails on,off

docker:
	docker compose up --build
