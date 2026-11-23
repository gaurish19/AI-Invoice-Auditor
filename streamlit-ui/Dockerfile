# Pinned minor version; never use the `latest` tag.
FROM python:3.11-slim-bookworm

WORKDIR /app

# curl is required by the compose-level healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY .streamlit/ ./.streamlit/
COPY lib/ ./lib/
COPY views/ ./views/

RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8501

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]