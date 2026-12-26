FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
COPY ui/requirements.txt ui/requirements.txt
RUN pip install -r ui/requirements.txt

COPY . .
RUN useradd -m appuser && chown -R appuser /app
USER appuser

# PORT is set by Render / Railway / Cloud Run / HF Spaces; defaults to 8000.
ENV PORT=8000
EXPOSE 8000 8501

# SERVICE=web (web console + API, default), ui (Streamlit) or mcp (MCP over HTTP)
ENV SERVICE=web
CMD ["sh", "-c", "if [ \"$SERVICE\" = web ] || [ \"$SERVICE\" = api ]; then uvicorn api.main:app --host 0.0.0.0 --port ${PORT}; \
elif [ \"$SERVICE\" = mcp ]; then python -m mcp_server.server --http; \
else streamlit run ui/app.py --server.port ${PORT} --server.address 0.0.0.0; fi"]
