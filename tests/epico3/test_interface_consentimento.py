"""Épico 3 pela interface (Streamlit AppTest): aviso antes do primeiro consentimento,
recibo, verificação com registro na cadeia, histórico confirmado no AuditLog,
revogação, expurgo na fintech, trilha do auditor e simulação de incidente."""

from __future__ import annotations

import pytest

from ssi_poc4 import paths

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

SENHA = "Interface-Forte#2026"


@pytest.fixture
def app(monkeypatch, artefatos):
    monkeypatch.setenv("SSI_CHAIN_BACKEND", "eth-tester")
    monkeypatch.setenv("SSI_LLM_BACKEND", "mock")
    monkeypatch.setenv("SSI_CONTRACTS_ARTIFACTS", str(artefatos))
    return AppTest.from_file(
        str(paths.project_root() / "app" / "streamlit_app.py"), default_timeout=300
    )


def _botoes(at, prefixo):
    return [b for b in at.button if b.label.startswith(prefixo)]


def _clicar(at, prefixo):
    _botoes(at, prefixo)[0].click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def _textos(at):
    return [m.value for m in (*at.markdown, *at.caption, *at.success, *at.warning, *at.info)]


def test_consentimento_auditoria_e_expurgo_pela_interface(app):
    at = app.run()
    next(t for t in at.text_input if t.label.startswith("Senha (12+")).input(SENHA)
    next(t for t in at.text_input if t.label == "Confirme a senha").input(SENHA)
    _clicar(at, "Criar identidade")
    sessao = at.session_state["carteira_sessao"]
    _clicar(at, "Emitir credencial")
    _clicar(at, "Enviar pedido ao titular")

    # US23: sem aceite do aviso, não há como consentir
    assert not _botoes(at, "Consentir e apresentar")
    assert any("aviso de privacidade" in t for t in _textos(at))
    _clicar(at, "Li e aceito o aviso")
    assert sessao.carteira.aviso_aceito["versao"]

    # US09: consentir gera recibo; a fintech verifica e registra na cadeia
    _clicar(at, "Consentir e apresentar")
    assert len(sessao.carteira.consentimentos) == 1
    _clicar(at, "Verificar apresentação")
    resultado = at.session_state["resultado_verificacao"]
    assert resultado["valido"], resultado["motivo"]
    assert "consentimento_cadeia" in resultado["etapas"] and "auditoria" in resultado["etapas"]

    # US03/US11: Meus dados mostra o acesso confirmado e íntegro; o auditor vê só o hash
    at.run()
    assert any("Histórico local íntegro" in t for t in _textos(at))
    assert any(b.label.startswith("Exportar tudo") for b in at.get("download_button"))

    # US24: Meus dados lista o recibo (não só a contagem)
    tabelas = [str(t.value) for t in at.table] + _textos(at)  # st.table (ou texto, sem pyarrow)
    assert any("Análise de crédito" in t and "vigente" in t for t in tabelas)

    # US25: com consentimento vigente, o expurgo da fintech não apaga e explica o porquê
    _clicar(at, "Executar expurgo (retenção)")
    assert any("Nada a expurgar" in i.value and "vigente" in i.value for i in at.info)
    assert len(at.session_state["carteira_sessao"].carteira.acessos) == 1

    # US10: revogar o consentimento
    _clicar(at, "Revogar consentimento")
    assert sessao.carteira.consentimentos[0]["status"] == "revogado"

    # US25: depois da revogação, o expurgo apaga e mostra o resultado na própria aba
    _clicar(at, "Executar expurgo (retenção)")
    assert any("1 registro(s) apagado(s)" in m.value for m in at.success)
    assert any("Nenhum dado guardado" in t for t in _textos(at))

    # Expurgo da carteira: recibo recém-revogado ainda está no prazo -> nada a apagar
    _clicar(at, "Executar expurgo agora")
    assert any("Nada a expurgar" in i.value for i in at.info)
    assert len(sessao.carteira.consentimentos) == 1

    # US26: simulação de incidente pela aba Auditoria
    next(s for s in at.selectbox if s.label == "Cenário").set_value("C3")
    _clicar(at, "Simular incidente")
    registro, rascunho = at.session_state["incidente"]
    assert registro["cenario"] == "C3" and "Assunto:" in rascunho
