"""Modelo de linguagem e *embeddings* do agente, sempre locais (US15).

``SSI_LLM_BACKEND``:

- ``ollama``: ``ChatOllama`` (``OLLAMA_MODEL``, padrão ``llama3.1:8b``, com suporte a
  *tool calling*) e ``OllamaEmbeddings`` (``OLLAMA_EMBED_MODEL``, padrão
  ``nomic-embed-text``), no ``OLLAMA_HOST`` (validado como local);
- ``mock`` (padrão, CI e testes): :class:`~ssi_poc4.agent.simulado.ModeloSimulado`,
  determinístico, com *tool calling*, e *embeddings* por *hashing* de palavras
  (:class:`~ssi_poc4.agent.rag.EmbeddingLocal`). Nenhum dos dois usa rede.

Não há backend para APIs de IA de terceiros.
"""

from __future__ import annotations

import os

from ssi_poc4.agent.local import desativar_telemetria, exigir_endpoint_local

BACKENDS = ("mock", "ollama")
MODELO_PADRAO = "llama3.1:8b"
EMBED_PADRAO = "nomic-embed-text"
HOST_PADRAO = "http://localhost:11434"
TEMPERATURA = 0.1
# Desempenho em CPU: mantém o modelo carregado entre mensagens (o padrão do Ollama
# descarrega após 5 min, e recarregar um 8B leva dezenas de segundos) e limita o
# tamanho da resposta. Ajustáveis por OLLAMA_KEEP_ALIVE e OLLAMA_NUM_PREDICT.
KEEP_ALIVE = "30m"
NUM_PREDICT = 320
# Janela explícita: regras + ferramenta + contexto + histórico cabem com folga; sem ela, a
# janela padrão do Ollama pode cortar o início do prompt sem aviso.
NUM_CTX = 4096


def backend_configurado(backend: str | None = None) -> str:
    escolhido = (backend or os.environ.get("SSI_LLM_BACKEND", "mock")).strip().lower()
    if escolhido not in BACKENDS:
        raise ValueError(f"SSI_LLM_BACKEND={escolhido!r} inválido (use {' | '.join(BACKENDS)}).")
    return escolhido


def host_ollama() -> str:
    return exigir_endpoint_local(os.environ.get("OLLAMA_HOST", HOST_PADRAO))


def nome_modelo() -> str:
    return os.environ.get("OLLAMA_MODEL", MODELO_PADRAO)


def criar_modelo(backend: str | None = None):
    """Modelo de chat do agente (ainda sem ferramentas; o agente faz ``bind_tools``)."""
    desativar_telemetria()
    if backend_configurado(backend) == "mock":
        from ssi_poc4.agent.simulado import ModeloSimulado

        return ModeloSimulado()
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=nome_modelo(),
        base_url=host_ollama(),
        temperature=TEMPERATURA,
        keep_alive=os.environ.get("OLLAMA_KEEP_ALIVE", KEEP_ALIVE),
        num_predict=int(os.environ.get("OLLAMA_NUM_PREDICT", NUM_PREDICT)),
        num_ctx=int(os.environ.get("OLLAMA_NUM_CTX", NUM_CTX)),
    )


def criar_embeddings(backend: str | None = None):
    desativar_telemetria()
    if backend_configurado(backend) == "mock":
        from ssi_poc4.agent.rag import EmbeddingLocal

        return EmbeddingLocal()
    from langchain_ollama import OllamaEmbeddings

    return OllamaEmbeddings(
        model=os.environ.get("OLLAMA_EMBED_MODEL", EMBED_PADRAO), base_url=host_ollama()
    )


def descricao(backend: str | None = None) -> str:
    if backend_configurado(backend) == "mock":
        return "mock (modelo simulado, determinístico)"
    return f"ollama {nome_modelo()} em {os.environ.get('OLLAMA_HOST', HOST_PADRAO)}"
