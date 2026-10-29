"""Abas Banco, Fintech e Carteira → Credenciais de ponta a ponta (Streamlit AppTest).

Banco emite para a carteira aberta; fintech pede maioridade e faixa de renda; o
titular revela só isso; a fintech verifica; a reutilização é recusada; o banco revoga
e a nova apresentação é recusada; o titular pede correção e o banco reemite.
"""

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
        str(paths.project_root() / "app" / "streamlit_app.py"), default_timeout=120
    )


def _botao(at, rotulo):
    return next(b for b in at.button if b.label == rotulo)


def _clicar(at, rotulo):
    _botao(at, rotulo).click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def _erros(at):
    """Erros da interface, exceto o resultado (esperado) de uma verificação recusada."""
    return [e.value for e in at.error if not e.value.startswith("Apresentação **recusada**")]


def _tem_pedido_na_carteira(at):
    return any(b.label in ("Consentir e apresentar", "Recusar pedido") for b in at.button)


def _consentir_e_apresentar(at):
    """Épico 3: na primeira vez, aceita o aviso de privacidade; depois consente e apresenta."""
    aceite = [b for b in at.button if b.label.startswith("Li e aceito o aviso")]
    if aceite:
        aceite[0].click()
        at.run()
    _clicar(at, "Consentir e apresentar")


def _criar_e_emitir(at):
    next(t for t in at.text_input if t.label.startswith("Senha (12+")).input(SENHA)
    next(t for t in at.text_input if t.label == "Confirme a senha").input(SENHA)
    _clicar(at, "Criar identidade")
    _clicar(at, "Emitir credencial")
    return at.session_state["carteira_sessao"]


def test_titular_recusa_o_pedido(app):
    at = app.run()
    sessao = _criar_e_emitir(at)
    _clicar(at, "Enviar pedido ao titular")
    assert _tem_pedido_na_carteira(at)

    _clicar(at, "Recusar pedido")
    assert not _erros(at), _erros(at)
    assert at.session_state["pedido_fintech"]["situacao"] == "recusado"
    assert "apresentacao" not in at.session_state
    assert not _tem_pedido_na_carteira(at)
    assert any("recusou o pedido" in w.value for w in at.warning)
    assert not any(b.label == "Verificar apresentação" for b in at.button)
    assert sessao.carteira.historico[-1]["tipo"] == "pedido_recusado"

    # Um novo pedido volta a aparecer na Carteira
    _clicar(at, "Enviar pedido ao titular")
    assert at.session_state["pedido_fintech"]["situacao"] == "pendente"
    assert _tem_pedido_na_carteira(at)


def test_fluxo_de_credenciais_pela_interface(app):
    at = app.run()
    next(t for t in at.text_input if t.label.startswith("Senha (12+")).input(SENHA)
    next(t for t in at.text_input if t.label == "Confirme a senha").input(SENHA)
    _clicar(at, "Criar identidade")
    sessao = at.session_state["carteira_sessao"]

    # Banco emite para a carteira aberta (DID já preenchido)
    _clicar(at, "Emitir credencial")
    assert not _erros(at), _erros(at)
    assert len(sessao.carteira.credenciais) == 1
    assert sessao.carteira.atributos["renda_faixa"]["valor"] == "3k_5k"

    # Fintech pede maioridade e faixa de renda
    _clicar(at, "Enviar pedido ao titular")
    assert at.session_state["pedido_fintech"]["atributos"] == ["maior_de_18", "renda_faixa"]

    # Titular apresenta (só o pedido) e a fintech verifica
    _consentir_e_apresentar(at)
    assert len(at.session_state["apresentacao"]["disclosures"]) == 2
    # Pedido respondido sai da Carteira; a fintech o vê como respondido
    assert at.session_state["pedido_fintech"]["situacao"] == "respondido"
    assert not _tem_pedido_na_carteira(at)
    assert any("respondido pelo titular" in c.value for c in at.caption)
    _clicar(at, "Verificar apresentação")
    resultado = at.session_state["resultado_verificacao"]
    assert resultado["valido"], resultado["motivo"]
    assert resultado["atributos"] == {"maior_de_18": True, "renda_faixa": "3k_5k"}

    # Replay recusado
    _clicar(at, "Reenviar a mesma apresentação (teste de replay)")
    assert at.session_state["resultado_verificacao"]["codigo"] == "challenge"

    # Retificação pela carteira, atendida pelo banco
    next(t for t in at.text_input if t.label == "Valor correto").input("alto")
    next(s for s in at.selectbox if s.label == "Atributo").set_value("score_faixa")
    _clicar(at, "Enviar solicitação")
    assert len(at.session_state["solicitacoes_banco"]) == 1
    antiga = sessao.carteira.credenciais[0]["id"]
    _clicar(at, "Atender")
    assert not _erros(at), _erros(at)
    assert [c["id"] for c in sessao.carteira.credenciais] != [antiga]
    assert sessao.carteira.atributos["score_faixa"]["valor"] == "alto"

    # Banco revoga a credencial vigente; nova apresentação é recusada
    _clicar(at, "Enviar pedido ao titular")
    _consentir_e_apresentar(at)
    _clicar(at, "Revogar")
    _clicar(at, "Verificar apresentação")
    resultado = at.session_state["resultado_verificacao"]
    assert not resultado["valido"] and resultado["codigo"] == "revogada"
