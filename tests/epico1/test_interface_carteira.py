"""Aba Carteira de ponta a ponta (Streamlit AppTest, sem navegador).

Cria a identidade, fecha, reabre com senha + TOTP, cadastra um atributo,
resolve o DID na aba Fintech e exclui a identidade, conferindo o comprovante.
"""

from __future__ import annotations

import json

import pytest

from ssi_poc4 import paths
from ssi_poc4.identity import mfa

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

SENHA = "Interface-Forte#2026"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("SSI_CHAIN_BACKEND", "eth-tester")
    monkeypatch.setenv("SSI_LLM_BACKEND", "mock")
    return AppTest.from_file(
        str(paths.project_root() / "app" / "streamlit_app.py"), default_timeout=120
    )


@pytest.fixture(autouse=True)
def _artefatos(monkeypatch, artefatos):
    monkeypatch.setenv("SSI_CONTRACTS_ARTIFACTS", str(artefatos))


def _campo(at, rotulo):
    return next(w for w in at.text_input if w.label == rotulo)


def _botao(at, rotulo):
    return next(b for b in at.button if b.label == rotulo)


def _sem_excecao(at):
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def test_ciclo_da_carteira_pela_interface(app):
    at = app.run()
    _sem_excecao(at)

    # Criar identidade
    _campo(at, "Senha (12+ caracteres, 3 tipos)").input(SENHA)
    _campo(at, "Confirme a senha").input(SENHA)
    _botao(at, "Criar identidade").click()
    at.run()
    _sem_excecao(at)
    sessao = at.session_state["carteira_sessao"]
    did = sessao.carteira.did
    segredo = sessao.carteira.segredo_totp
    assert any(did in m.value for m in at.markdown)

    # Atributo
    _campo(at, "Atributo").input("renda_faixa")
    _campo(at, "Valor").input("5k_10k")
    _botao(at, "Salvar atributo").click()
    at.run()
    _sem_excecao(at)
    assert (
        at.session_state["carteira_sessao"].carteira.atributos["renda_faixa"]["valor"] == "5k_10k"
    )

    # Fechar e reabrir com senha + TOTP
    _botao(at, "Fechar carteira").click()
    at.run()
    _campo(at, "Senha").input(SENHA)
    _campo(at, "Código TOTP (6 dígitos)").input(mfa.codigo_atual(segredo))
    _botao(at, "Abrir").click()
    at.run()
    _sem_excecao(at)
    assert at.session_state["carteira_sessao"].carteira.did == did

    # Verificador resolve o DID só pela cadeia
    _campo(at, "DID do titular").input(did)
    at.run()
    _sem_excecao(at)
    documentos = [json.loads(j.value) if isinstance(j.value, str) else j.value for j in at.json]
    assert any(doc.get("didDocument", {}).get("id") == did for doc in documentos)

    # Excluir identidade
    excluir = [w for w in at.text_input if w.label == "Senha"]
    excluir[-1].input(SENHA)
    _campo(at, "Código TOTP").input(mfa.codigo_atual(segredo))
    next(c for c in at.checkbox if c.label.startswith("Entendo")).check()
    _botao(at, "Excluir identidade").click()
    at.run()
    _sem_excecao(at)
    comprovante = at.session_state["comprovante"]
    assert "did_desativado" in comprovante["operacoes"]
    assert did not in str(comprovante)
    assert "carteira_sessao" not in at.session_state
    assert not (paths.data_dir() / "carteira.enc.json").exists()


def test_chave_guardioes_e_recuperacao_pela_interface(app):
    at = app.run()
    _campo(at, "Senha (12+ caracteres, 3 tipos)").input(SENHA)
    _campo(at, "Confirme a senha").input(SENHA)
    _botao(at, "Criar identidade").click()
    at.run()
    carteira = at.session_state["carteira_sessao"].carteira
    controlador_inicial = carteira.endereco_controlador

    def clicar(rotulo):
        _botao(at, rotulo).click()
        at.run()

    # Rotação: concluir antes do prazo mostra o erro do contrato (e ele sobrevive ao rerun)
    clicar("Agendar rotação de chave")
    _sem_excecao(at)
    clicar("Concluir rotação")
    assert any("TooEarly" in e.value for e in at.error)
    clicar("Avançar OWNER_DELAY")
    clicar("Concluir rotação")
    _sem_excecao(at)
    carteira = at.session_state["carteira_sessao"].carteira
    assert carteira.endereco_controlador != controlador_inicial

    # Guardiões simulados (2 de 3) e recuperação
    clicar("Configurar guardiões simulados (2 de 3)")
    clicar("Avançar OWNER_DELAY")
    clicar("Executar troca de guardiões")
    _sem_excecao(at)
    clicar("Gerar nova chave no dispositivo de recuperação")
    nova = at.session_state["chave_recuperacao"]
    clicar("G1 vota")
    clicar("G2 vota")
    _sem_excecao(at)
    clicar("Avançar RECOVERY_DELAY")
    clicar("Concluir recuperação")
    _sem_excecao(at)
    assert at.session_state["carteira_sessao"].carteira.endereco_controlador == nova.endereco

    # Exportação cifrada
    _campo(at, "Senha para o arquivo exportado").input("Exporta-Pela-UI#2026")
    clicar("Gerar exportação")
    _sem_excecao(at)
    assert at.session_state["exportacao"].startswith(b"{")
