"""US10 - Revogação de consentimento.

Critérios:
- a revogação é registrada na cadeia;
- depois dela, novas verificações e chamadas do agente são negadas.
"""

from __future__ import annotations

import pytest

from ssi_poc4.chain.client import TransacaoRevertida
from ssi_poc4.chain.consentimento import assinar_revogacao
from ssi_poc4.consent import recibos
from ssi_poc4.credentials import verifier as v
from ssi_poc4.credentials.holder import ErroCarteiraCredencial
from ssi_poc4.identity import recovery
from ssi_poc4.identity.keys import gerar_par_de_chaves


def test_revogacao_registrada_na_cadeia(sessao, infra, fintech, fluxo):
    recibo, resultado = fluxo()
    assert resultado.valido
    h = recibos.hash_recibo(recibo)
    recibos.revogar(sessao.carteira, h, infra.consentimentos)
    estado = infra.consentimentos.estado(h)
    assert estado.revogado and estado.revogado_em > 0
    assert not infra.consentimentos.vigente(h, fintech.did)
    assert recibos.entrada(sessao.carteira, h)["status"] == "revogado"
    assert sessao.carteira.historico[-1]["tipo"] == "consentimento_revogado"


def test_apos_revogar_novas_verificacoes_sao_negadas(
    emitida, sessao, infra, pedir, consentir, apresentar, fintech
):
    pedido = pedir()
    recibo = consentir(pedido)
    ap = apresentar(pedido, recibo)  # apresentação feita antes da revogação
    recibos.revogar(sessao.carteira, recibos.hash_recibo(recibo), infra.consentimentos)

    resultado = fintech.verificar(ap)
    assert not resultado.valido and resultado.codigo == v.CONSENTIMENTO_CADEIA
    assert "revogado" in resultado.motivo
    # E a carteira não monta novas apresentações com o recibo revogado.
    with pytest.raises(ErroCarteiraCredencial):
        apresentar(pedir(), recibo)


def test_revogar_antes_do_verificador_registrar(
    emitida, sessao, infra, pedir, consentir, apresentar, fintech
):
    """Revogação de recibo ainda não registrado: a carteira registra e revoga, e a
    autorização não pode mais ser aproveitada pelo verificador."""
    pedido = pedir()
    recibo = consentir(pedido)
    ap = apresentar(pedido, recibo)
    h = recibos.hash_recibo(recibo)
    assert not infra.consentimentos.estado(h).registrado
    recibos.revogar(sessao.carteira, h, infra.consentimentos)
    assert infra.consentimentos.estado(h).revogado
    assert fintech.verificar(ap).codigo == v.CONSENTIMENTO_CADEIA


def test_ferramenta_do_agente_e_negada_apos_revogar(sessao, infra, fintech, fluxo):
    """A ferramenta do agente (Épico 4) consulta o ConsentRegistry pelo mesmo método."""
    recibo, _ = fluxo()
    h = recibos.hash_recibo(recibo)
    assert infra.consentimentos.vigente(h, fintech.did)
    recibos.revogar(sessao.carteira, h, infra.consentimentos)
    assert not infra.consentimentos.vigente(h, fintech.did)


def test_so_o_titular_revoga(sessao, infra, fintech, fluxo):
    recibo, _ = fluxo()
    h = recibos.hash_recibo(recibo)
    falsa = assinar_revogacao(
        gerar_par_de_chaves(),
        chain_id=infra.cliente.chain_id,
        contrato=infra.consentimentos.endereco,
        hash_recibo=h,
    )
    with pytest.raises(TransacaoRevertida, match="InvalidSignature"):
        infra.consentimentos.revogar(h, falsa, relayer=fintech.chave)
    assert infra.consentimentos.vigente(h, fintech.did)


def test_revogacao_depois_de_rotacionar_a_chave(sessao, infra, fintech, fluxo):
    recibo, _ = fluxo()
    recovery.agendar_rotacao(sessao, infra.registro_did)
    infra.cliente.avancar_tempo(infra.registro_did.owner_delay + 1)
    recovery.concluir_rotacao(sessao, infra.registro_did)
    h = recibos.hash_recibo(recibo)
    recibos.revogar(sessao.carteira, h, infra.consentimentos)  # assinada pela nova chave
    assert infra.consentimentos.estado(h).revogado


def test_did_desativado_invalida_todos_os_consentimentos(sessao, infra, fintech, fluxo):
    recibo, _ = fluxo()
    h = recibos.hash_recibo(recibo)
    infra.registro_did.desativar(sessao.carteira.did, sessao.carteira.par_de_chaves())
    assert not infra.consentimentos.vigente(h, fintech.did)


def test_revogar_todos_de_um_verificador(sessao, infra, fintech, pedir, consentir, emitida):
    from ssi_poc4.credentials.verifier import Verificador

    outra = Verificador(gerar_par_de_chaves(), infra)
    consentir(pedir())
    consentir(pedir(["cpf"]))
    consentir(outra.criar_pedido(["maior_de_18"], "análise de crédito").para_dict())
    assert (
        recibos.revogar_todos(sessao.carteira, infra.consentimentos, verificador=fintech.did) == 2
    )
    vigentes = [i for i in sessao.carteira.consentimentos if i["status"] == "vigente"]
    assert [i["recibo"]["verificador"] for i in vigentes] == [outra.did]


def test_exclusao_da_identidade_revoga_na_cadeia(
    sessao, infra, fintech, fluxo, senha, totp, tmp_path
):
    """Integração com a US20: "Excluir identidade" revoga os consentimentos no ConsentRegistry."""
    from ssi_poc4.privacy.deletion import excluir_identidade

    recibo, _ = fluxo()
    sessao.salvar()  # a exclusão abre a carteira a partir do arquivo
    excluir_identidade(
        senha,
        totp(sessao),
        infra.registro_did,
        caminho=sessao.caminho,
        pasta_comprovantes=tmp_path / "comp",
        consentimentos=infra.consentimentos,
    )
    assert infra.consentimentos.estado(recibos.hash_recibo(recibo)).revogado
