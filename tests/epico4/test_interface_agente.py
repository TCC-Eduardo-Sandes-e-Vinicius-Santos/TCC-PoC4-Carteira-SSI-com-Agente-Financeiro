"""Épico 4 pela interface (Streamlit AppTest): o chat do agente nega sem consentimento,
libera com consentimento vigente, mostra a PII ao titular (detokenizada só na exibição)
e o prompt registrado contém apenas tokens."""

from __future__ import annotations

import json

import pytest

from ssi_poc4 import paths

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

SENHA = "Interface-Forte#2026"
CPF = "123.456.789-09"


@pytest.fixture
def app(monkeypatch, artefatos):
    monkeypatch.setenv("SSI_CHAIN_BACKEND", "eth-tester")
    monkeypatch.setenv("SSI_LLM_BACKEND", "mock")
    monkeypatch.setenv("SSI_RAG_STORE", "memoria")  # ChromaDB: tests/epico4/test_rag.py
    monkeypatch.setenv("SSI_CONTRACTS_ARTIFACTS", str(artefatos))
    return AppTest.from_file(
        str(paths.project_root() / "app" / "streamlit_app.py"), default_timeout=300
    )


def _clicar(at, prefixo):
    next(b for b in at.button if b.label.startswith(prefixo)).click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def _perguntar(at, texto):
    at.chat_input[0].set_value(texto).run()
    assert not at.exception, [e.value for e in at.exception]
    return at.session_state["agente_chat"][-1]


def test_chat_do_agente_pela_interface(app):
    at = app.run()
    assert any("Abra a carteira" in i.value for i in at.info)  # sem carteira, sem agente
    # (o agente só é criado na primeira mensagem: abrir a aba não indexa nem chama o LLM)

    next(t for t in at.text_input if t.label.startswith("Senha (12+")).input(SENHA)
    next(t for t in at.text_input if t.label == "Confirme a senha").input(SENHA)
    _clicar(at, "Criar identidade")
    _clicar(at, "Emitir credencial")

    # US14: sem consentimento, a ferramenta nega
    item = _perguntar(at, f"Meu CPF é {CPF}, posso pedir crédito?")
    assert {c["status"] for c in item["chamadas"]} == {"negado"}
    # US13: o prompt e a resposta guardados estão tokenizados...
    assert CPF not in json.dumps(item["prompt"], ensure_ascii=False)
    assert "<CPF_1>" in item["pergunta"] and CPF not in item["resposta"]
    # ...e o titular vê o CPF de volta (detokenização só na exibição)
    exibido = [m.value for m in at.markdown]
    assert any(CPF in m for m in exibido)
    assert not any("<CPF_1>" in m for m in exibido)

    # Pedido -> aviso -> consentimento -> verificação (registra no ConsentRegistry)
    _clicar(at, "Enviar pedido ao titular")
    _clicar(at, "Li e aceito o aviso")
    _clicar(at, "Consentir e apresentar")
    _clicar(at, "Verificar apresentação")
    assert at.session_state["resultado_verificacao"]["valido"]

    # US14: com consentimento vigente, libera na forma mínima (faixa / predicado)
    item = _perguntar(at, "Posso pedir crédito?")
    liberados = {c["atributo"]: c for c in item["chamadas"] if c["status"] == "liberado"}
    assert set(liberados) == {"maior_de_18", "renda_faixa"}
    assert liberados["renda_faixa"]["forma"] == "faixa"
    assert "Não tomo decisões de crédito" in item["resposta"]

    # Atributo não consentido continua negado
    item = _perguntar(at, "Qual é o meu score?")
    assert item["chamadas"][0]["status"] == "negado"

    # Histórico local registra a consulta, sem o valor
    eventos = [
        h
        for h in at.session_state["carteira_sessao"].carteira.historico
        if h["tipo"] == "atributo_solicitado_pelo_agente"
    ]
    assert {e["resultado"] for e in eventos} == {"liberado", "negado"}
    assert "5k_10k" not in json.dumps(eventos) and "3k_5k" not in json.dumps(eventos)

    # Encerrar descarta a conversa e o vault
    vault = at.session_state["agente"].vault
    _clicar(at, "Encerrar atendimento")
    assert "agente_chat" not in at.session_state and "agente" not in at.session_state
    assert not vault.ativo
    assert not any(b.label == "Encerrar atendimento" for b in at.button)
