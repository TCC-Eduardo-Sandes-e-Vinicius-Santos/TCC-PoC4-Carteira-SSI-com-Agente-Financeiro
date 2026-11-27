"""US15 - Processamento local da IA.

Critérios:
- o LLM (``llama3.1:8b`` ou outro com *tool calling*) é servido localmente via Ollama;
- um teste com a marca ``llm`` confirma que o modelo configurado aceita a ferramenta
  ``solicitar_atributo`` (``bind_tools``);
- o fluxo do agente não faz requisições HTTP a APIs externas de IA.
"""

from __future__ import annotations

import os
import re
import socket

import pytest

from ssi_poc4 import paths, preflight
from ssi_poc4.agent import llm
from ssi_poc4.agent.local import (
    TELEMETRIA_DESLIGADA,
    EndpointExterno,
    desativar_telemetria,
    exigir_endpoint_local,
)

PROVEDORES_EXTERNOS = (
    "openai",
    "anthropic",
    "langchain-openai",
    "langchain-anthropic",
    "langchain-google",
    "google-generativeai",
    "google-genai",
    "cohere",
    "mistralai",
    "groq",
    "together",
    "replicate",
    "pinecone",
)
# (huggingface-hub aparece no lock só como dependência do tokenizers/ChromaDB: é uma
# biblioteca aberta, e nenhum código da PoC a usa para chamar modelos remotos.)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://127.0.0.1:11434",
        "http://[::1]:11434",
        "http://ollama:11434",  # serviço do Compose (rede interna)
        "http://host.docker.internal:11434",
        "http://192.168.0.10:11434",
        "http://10.0.0.5:11434",
        "ollama:11434",
    ],
)
def test_endpoints_locais_aceitos(url):
    assert exigir_endpoint_local(url, resolver=False) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://api.openai.com/v1",
        "https://api.anthropic.com",
        "http://8.8.8.8:11434",
        "https://ollama.example.com:11434",
        "ftp://localhost:11434",
    ],
)
def test_endpoints_externos_recusados(url):
    with pytest.raises(EndpointExterno):
        exigir_endpoint_local(url, resolver=False)


def test_modelo_ollama_so_com_host_local(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "https://api.openai.com")
    with pytest.raises(EndpointExterno):
        llm.criar_modelo("ollama")
    with pytest.raises(EndpointExterno):
        llm.criar_embeddings("ollama")
    monkeypatch.setenv("OLLAMA_HOST", "http://localhost:11434")
    modelo = llm.criar_modelo("ollama")
    assert type(modelo).__name__ == "ChatOllama"
    assert modelo.model == llm.MODELO_PADRAO and modelo.base_url == "http://localhost:11434"


def test_preflight_recusa_ollama_externo():
    env = {
        "SSI_CHAIN_BACKEND": "eth-tester",
        "SSI_LLM_BACKEND": "ollama",
        "OLLAMA_HOST": "https://api.openai.com",
        "SSI_PREFLIGHT_TIMEOUT": "0",
    }
    resultado = preflight.verificar(env)
    assert any("não é local" in e for e in resultado.erros)


def test_so_backends_locais():
    assert llm.BACKENDS == ("mock", "ollama")
    with pytest.raises(ValueError):
        llm.backend_configurado("openai")


def test_dependencias_sem_api_de_ia_de_terceiros():
    for arquivo in ("requirements.in", "requirements.txt"):
        nomes = {
            re.split(r"[<>=;\[ ]", linha.strip(), maxsplit=1)[0].lower()
            for linha in (paths.project_root() / arquivo).read_text().splitlines()
            if linha.strip() and not linha.lstrip().startswith(("#", "-"))
        }
        assert not nomes & set(PROVEDORES_EXTERNOS), (
            f"{arquivo}: {nomes & set(PROVEDORES_EXTERNOS)}"
        )
    codigo = "\n".join(p.read_text() for p in (paths.project_root() / "src").rglob("*.py"))
    assert not re.search(r"^\s*(from|import) (openai|anthropic|langchain_openai)\b", codigo, re.M)


def test_telemetria_desligada(monkeypatch):
    for var in TELEMETRIA_DESLIGADA:
        monkeypatch.setenv(var, "true")
    llm.criar_modelo("mock")
    for var, valor in TELEMETRIA_DESLIGADA.items():
        assert os.environ[var] == valor
    env = {"LANGSMITH_TRACING": "true"}
    desativar_telemetria(env)
    assert env["LANGSMITH_TRACING"] == "false"


@pytest.fixture
def sem_rede_externa(monkeypatch):
    """Falha o teste se algo tentar abrir conexão fora do loopback."""
    tentativas = []
    connect_original = socket.socket.connect

    def bloquear(endereco):
        host = endereco[0] if isinstance(endereco, tuple) else endereco
        if host not in ("127.0.0.1", "::1", "localhost"):
            tentativas.append(endereco)
            raise OSError(f"conexão externa bloqueada no teste: {endereco}")
        return endereco

    def connect(self, endereco):
        bloquear(endereco)
        return connect_original(self, endereco)

    def create_connection(endereco, *args, **kwargs):
        bloquear(endereco)
        raise OSError("sem rede no teste")

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "create_connection", create_connection)
    return tentativas


def test_fluxo_do_agente_sem_requisicao_externa(sem_rede_externa, monkeypatch, fluxo, agente):
    # Mesmo com tracing ligado no ambiente, nada sai da máquina.
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_chave_falsa_de_teste")
    desativar_telemetria()
    fluxo()
    for pergunta in ("Meu CPF é 123.456.789-09, posso pedir crédito?", "Como revogo?"):
        agente.responder(pergunta)
    assert sem_rede_externa == []


# --------------------------------------------------------------------------- #
# Ollama real (pytest -m llm, fora do CI)
# --------------------------------------------------------------------------- #
@pytest.mark.llm
def test_modelo_configurado_aceita_a_ferramenta(ferramenta):
    """``bind_tools`` com ``solicitar_atributo`` e uma chamada real ao Ollama local."""
    modelo = llm.criar_modelo("ollama")
    com_ferramenta = modelo.bind_tools([ferramenta.como_ferramenta()])
    resposta = com_ferramenta.invoke(
        "Use a ferramenta solicitar_atributo para obter o atributo renda_faixa com a "
        "finalidade 'análise de crédito'."
    )
    assert resposta.tool_calls, "o modelo não chamou a ferramenta (suporta tool calling?)"
    assert resposta.tool_calls[0]["name"] == "solicitar_atributo"


@pytest.mark.llm
def test_agente_real_ponta_a_ponta(fluxo, ferramenta, vault):
    from ssi_poc4.agent.agente import AgenteFinanceiro
    from ssi_poc4.agent.rag import criar_base

    fluxo()
    base = criar_base(llm.criar_embeddings("ollama"), store="memoria")
    agente = AgenteFinanceiro(llm.criar_modelo("ollama"), base, ferramenta, vault)
    r = agente.responder("Meu CPF é 123.456.789-09. Qual é a minha faixa de renda?")
    assert "123.456.789-09" not in str(r.prompt)
    assert r.texto


def test_inicio_do_prompt_estavel_entre_mensagens(agente, fluxo):
    """Desempenho em CPU: regras e histórico vêm antes do contexto variável, então o
    Ollama reaproveita o cache do prefixo do prompt de uma mensagem para a outra."""
    fluxo()
    primeira = agente.responder("Como revogo uma autorização?")
    segunda = agente.responder("Quais são as taxas do crédito pessoal?")
    assert primeira.prompt[0] == segunda.prompt[0]  # mesmas regras, sem contexto embutido
    assert "### Contexto" not in primeira.prompt[0]["conteudo"]
    # a 2ª chamada começa com as regras + a 1ª pergunta (sem contexto) + a 1ª resposta
    assert segunda.prompt[1]["conteudo"] == primeira.pergunta
    assert segunda.prompt[2]["conteudo"] == primeira.texto
    assert "### Contexto" in segunda.prompt[3]["conteudo"]
