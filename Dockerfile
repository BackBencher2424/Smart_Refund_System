FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd -m appuser && chown -R appuser /app
USER appuser

# PORT is set by Render / Railway / Cloud Run / HF Spaces; defaults to 8501.
ENV PORT=8501
EXPOSE 8501 8000

# SERVICE=ui (Streamlit), api (FastAPI) or mcp (MCP over HTTP)
ENV SERVICE=ui
CMD ["sh", "-c", "if [ \"$SERVICE\" = api ]; then uvicorn api.main:app --host 0.0.0.0 --port ${PORT}; \
elif [ \"$SERVICE\" = mcp ]; then python -m mcp_server.server --http; \
else streamlit run app.py --server.port ${PORT} --server.address 0.0.0.0; fi"]
