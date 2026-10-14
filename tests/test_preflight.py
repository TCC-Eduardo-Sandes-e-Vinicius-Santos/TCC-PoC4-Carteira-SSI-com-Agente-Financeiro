"""Testes do preflight: config inconsistente deve falhar cedo, com mensagem útil."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ..src.ssi_poc4 import preflight


class _Fake(BaseHTTPRequestHandler):
    modelos: list[str] = []

    def do_GET(self):  # Ollama: GET /api/tags
        self._responder({"models": [{"name": m} for m in self.modelos]})

    def do_POST(self):  # JSON-RPC: eth_chainId
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._responder({"jsonrpc": "2.0", "id": 1, "result": hex(31337)})

    def _responder(self, corpo):
        dados = json.dumps(corpo).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def log_message(self, *args):
        pass


@pytest.fixture
def servidor():
    def iniciar(modelos=()):
        handler = type("H", (_Fake,), {"modelos": list(modelos)})
        srv = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servidores.append(srv)
        return f"http://127.0.0.1:{srv.server_port}"

    servidores: list[HTTPServer] = []
    yield iniciar
    for srv in servidores:
        srv.shutdown()


def _porta_fechada() -> str:
    srv = HTTPServer(("127.0.0.1", 0), _Fake)
    porta = srv.server_port
    srv.server_close()
    return f"http://127.0.0.1:{porta}"


BASE = {"SSI_PREFLIGHT_TIMEOUT": "0"}


def test_eth_tester_e_mock_passam_sem_rede():
    res = preflight.verificar(
        {
            **BASE,
            "SSI_CHAIN_BACKEND": "eth-tester",
            "SSI_LLM_BACKEND": "mock",
            "OLLAMA_HOST": _porta_fechada(),
        }
    )
    assert res.erros == [] and res.avisos == []


def test_rpc_disponivel(servidor):
    res = preflight.verificar(
        {
            **BASE,
            "SSI_CHAIN_BACKEND": "rpc",
            "CHAIN_RPC_URL": servidor(),
            "SSI_LLM_BACKEND": "mock",
            "OLLAMA_HOST": _porta_fechada(),
        }
    )
    assert res.erros == []
    assert any("chainId 31337" in o for o in res.ok)


def test_rpc_indisponivel_falha():
    res = preflight.verificar(
        {
            **BASE,
            "SSI_CHAIN_BACKEND": "rpc",
            "CHAIN_RPC_URL": _porta_fechada(),
            "SSI_LLM_BACKEND": "mock",
            "OLLAMA_HOST": _porta_fechada(),
        }
    )
    assert any("Nó Ethereum indisponível" in e for e in res.erros)


def test_ollama_sem_perfil_ia_falha_com_dica():
    res = preflight.verificar(
        {
            **BASE,
            "SSI_CHAIN_BACKEND": "eth-tester",
            "SSI_LLM_BACKEND": "ollama",
            "OLLAMA_HOST": _porta_fechada(),
        }
    )
    assert len(res.erros) == 1 and "--profile ia" in res.erros[0]


def test_ollama_sem_modelo_falha_com_dica_de_pull(servidor):
    res = preflight.verificar(
        {
            **BASE,
            "SSI_CHAIN_BACKEND": "eth-tester",
            "SSI_LLM_BACKEND": "ollama",
            "OLLAMA_HOST": servidor(["nomic-embed-text:latest"]),
            "OLLAMA_MODEL": "llama3.1:8b",
            "OLLAMA_EMBED_MODEL": "nomic-embed-text",
        }
    )
    assert len(res.erros) == 1
    assert "llama3.1:8b" in res.erros[0] and "ollama-pull" in res.erros[0]


def test_ollama_com_modelos_passa(servidor):
    res = preflight.verificar(
        {
            **BASE,
            "SSI_CHAIN_BACKEND": "eth-tester",
            "SSI_LLM_BACKEND": "ollama",
            "OLLAMA_HOST": servidor(["llama3.1:8b", "nomic-embed-text:latest"]),
            "OLLAMA_MODEL": "llama3.1:8b",
            "OLLAMA_EMBED_MODEL": "nomic-embed-text",
        }
    )
    assert res.erros == []


def test_mock_com_ollama_ativo_avisa(servidor):
    res = preflight.verificar(
        {
            **BASE,
            "SSI_CHAIN_BACKEND": "eth-tester",
            "SSI_LLM_BACKEND": "mock",
            "OLLAMA_HOST": servidor(["llama3.1:8b"]),
        }
    )
    assert res.erros == [] and any("SSI_LLM_BACKEND=ollama" in a for a in res.avisos)


@pytest.mark.parametrize("var", ["SSI_CHAIN_BACKEND", "SSI_LLM_BACKEND"])
def test_backend_invalido(var):
    env = {
        **BASE,
        "SSI_CHAIN_BACKEND": "eth-tester",
        "SSI_LLM_BACKEND": "mock",
        "OLLAMA_HOST": _porta_fechada(),
        var: "xpto",
    }
    assert any(var in e for e in preflight.verificar(env).erros)


def test_main_retorna_1_em_erro(monkeypatch, capsys):
    monkeypatch.setenv("SSI_PREFLIGHT_TIMEOUT", "0")
    monkeypatch.setenv("SSI_CHAIN_BACKEND", "eth-tester")
    monkeypatch.setenv("SSI_LLM_BACKEND", "ollama")
    monkeypatch.setenv("OLLAMA_HOST", _porta_fechada())
    assert preflight.main(["--", "true"]) == 1
    assert "ERRO" in capsys.readouterr().err


@pytest.mark.parametrize("modelo", ["llama3:8b", "llama3", "llama2:7b"])
def test_modelo_sem_tool_calling_falha_sem_esperar_o_ollama(modelo):
    res = preflight.verificar(
        {
            **BASE,
            "SSI_PREFLIGHT_TIMEOUT": "30",  # não pode esperar: falha antes de contatar o Ollama
            "SSI_CHAIN_BACKEND": "eth-tester",
            "SSI_LLM_BACKEND": "ollama",
            "OLLAMA_HOST": _porta_fechada(),
            "OLLAMA_MODEL": modelo,
        }
    )
    assert len(res.erros) == 1 and "llama3.1:8b" in res.erros[0]
