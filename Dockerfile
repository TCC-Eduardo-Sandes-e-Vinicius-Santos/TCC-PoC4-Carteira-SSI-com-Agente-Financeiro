ARG PYTHON_VERSION=3.10



FROM python:${PYTHON_VERSION}-slim-bookworm AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential git \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY requirements.txt .
RUN pip install -r requirements.txt

ARG SOLC_VERSION=0.8.24
ENV SOLCX_BINARY_PATH=/opt/solcx
RUN mkdir -p "${SOLCX_BINARY_PATH}" \
    && python -c "import os, solcx; solcx.install_solc('${SOLC_VERSION}', solcx_binary_path=os.environ['SOLCX_BINARY_PATH'])"



FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime

ARG SOLC_VERSION=0.8.24
ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SOLCX_BINARY_PATH=/opt/solcx \
    SOLC_VERSION=${SOLC_VERSION} \
    SSI_DATA_DIR=/data \
    ANONYMIZED_TELEMETRY=False \
    LANGCHAIN_TRACING_V2=false \
    LANGSMITH_TRACING=false \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /home/app --create-home app \
    && mkdir -p /data /app \
    && chown -R app:app /data /app

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/solcx /opt/solcx

WORKDIR /app
COPY --chown=app:app contracts ./contracts
COPY --chown=app:app src ./src
COPY --chown=app:app app ./app
COPY --chown=app:app config ./config
COPY --chown=app:app .streamlit ./.streamlit
# Documentos lidos em tempo de execução (aviso exibido na carteira e registro de operações)
COPY --chown=app:app docs/conformidade/aviso-de-privacidade.md ./docs/conformidade/aviso-de-privacidade.md
COPY --chown=app:app docs/conformidade/registro-de-operacoes.yaml ./docs/conformidade/registro-de-operacoes.yaml

USER app
VOLUME ["/data"]
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)" || exit 1

CMD ["streamlit", "run", "app/streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501"]



FROM builder AS dev

ARG SOLC_VERSION=0.8.24
WORKDIR /app
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt

ENV SSI_CHAIN_BACKEND=eth-tester \
    SSI_LLM_BACKEND=mock \
    SOLC_VERSION=${SOLC_VERSION} \
    ANONYMIZED_TELEMETRY=False \
    PYTHONUNBUFFERED=1

COPY . .
CMD ["pytest", "-m", "not llm"]
