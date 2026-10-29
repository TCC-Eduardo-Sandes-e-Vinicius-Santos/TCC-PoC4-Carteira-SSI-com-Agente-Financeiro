"""US09 - Consentimento explícito.

Critérios:
- a carteira exibe atributos, verificador, finalidade e validade antes de qualquer envio;
- a aprovação gera recibo assinado com a chave do titular, cujo hash vai ao ConsentRegistry;
- sem recibo vigente, nenhum atributo é liberado;
- recibos expirados são tratados como inexistentes.
"""

from __future__ import annotations

import pytest

from ssi_poc4.chain.consentimento import assinar_consentimento
from ssi_poc4.consent import recibos
from ssi_poc4.credentials import verifier as v
from ssi_poc4.credentials.holder import ErroCarteiraCredencial
from ssi_poc4.identity.keys import gerar_par_de_chaves

DIA = 86400


def test_pedido_traz_tudo_que_a_carteira_exibe(pedir, fintech):
    pedido = pedir(["maior_de_18", "renda_faixa"], dias=30)
    assert pedido["verificador"] == fintech.did
    assert pedido["atributos"] == ["maior_de_18", "renda_faixa"]
    assert pedido["finalidade"] == "análise de crédito"
    assert pedido["validade_dias"] == 30


def test_recibo_assinado_e_registrado_na_cadeia(sessao, emitida, infra, fintech, fluxo):
    recibo, resultado = fluxo()
    assert resultado.valido, resultado.motivo
    assert recibo["holder"] == sessao.carteira.did and recibo["verificador"] == fintech.did
    assert recibo["atributos"] == ["maior_de_18", "renda_faixa"]
    assert recibo["valido_ate"] - recibo["emitido_em"] == 30 * DIA
    assert recibo["notice_version"]

    h = recibos.hash_recibo(recibo)
    estado = infra.consentimentos.estado(h)
    assert estado.registrado and not estado.revogado
    assert estado.titular == sessao.carteira.endereco_controlador
    assert estado.valido_ate == recibo["valido_ate"]
    assert infra.consentimentos.vigente(h, fintech.did)
    # A assinatura é do titular: refazê-la com a chave dele dá o mesmo resultado.
    assert recibo["assinatura"] == assinar_consentimento(
        sessao.carteira.par_de_chaves(),
        chain_id=infra.cliente.chain_id,
        contrato=infra.consentimentos.endereco,
        titular=sessao.carteira.did,
        verificador=fintech.did,
        hash_recibo=h,
        valido_ate=recibo["valido_ate"],
    )


def test_titular_pode_consentir_so_parte_do_pedido(pedir, consentir, apresentar, fintech):
    pedido = pedir(["maior_de_18", "renda_faixa", "cpf"])
    recibo = consentir(pedido, ["maior_de_18"])
    assert recibo["atributos"] == ["maior_de_18"]
    resultado = fintech.verificar(apresentar(pedido, recibo, ["maior_de_18"]))
    assert resultado.valido and resultado.atributos == {"maior_de_18": True}


def test_nao_consente_atributo_fora_do_pedido(pedir, consentir):
    with pytest.raises(recibos.ConsentimentoNegado, match="não solicitados"):
        consentir(pedir(["maior_de_18"]), ["maior_de_18", "cpf"])


def test_sem_recibo_a_carteira_nao_libera(emitida, pedir, apresentar):
    with pytest.raises(ErroCarteiraCredencial, match="Sem consentimento vigente"):
        apresentar(pedir())


def test_sem_recibo_o_verificador_nao_libera(emitida, pedir, consentir, apresentar, fintech):
    pedido = pedir()
    ap = apresentar(pedido, consentir(pedido))
    del ap["recibo"]
    resultado = fintech.verificar(ap)
    assert not resultado.valido and resultado.codigo == v.CONSENTIMENTO
    assert "Sem recibo" in resultado.motivo


def test_atributo_alem_do_recibo_e_recusado(emitida, sessao, pedir, consentir, apresentar, fintech):
    from ssi_poc4.credentials import holder

    pedido = pedir(["maior_de_18", "renda_faixa"])
    ap = apresentar(pedido, consentir(pedido, ["maior_de_18"]), ["maior_de_18"])
    ap["disclosures"].append(
        holder.disclosures_por_nome(sessao.carteira, emitida.id)["renda_faixa"]
    )
    resultado = fintech.verificar(ap)
    assert resultado.codigo == v.CONSENTIMENTO and "sem consentimento" in resultado.motivo


def test_recibo_expirado_e_inexistente(emitida, infra, pedir, consentir, apresentar, fintech):
    pedido = pedir(dias=1)
    recibo = consentir(pedido)
    infra.cliente.avancar_tempo(DIA + 1)
    # Na carteira: não é encontrado como vigente
    with pytest.raises(ErroCarteiraCredencial, match="não está vigente"):
        apresentar(pedido, recibo)
    # No verificador: mesmo apresentado, é recusado
    novo = pedir(dias=1)
    ap = apresentar(novo, consentir(novo))
    infra.cliente.avancar_tempo(DIA + 1)
    fintech.prazo_pedido = 10 * DIA  # isola a checagem do consentimento da do challenge
    resultado = fintech.verificar(ap)
    assert not resultado.valido and "expirado" in resultado.motivo


def test_autorizacao_falsificada_e_recusada_pela_cadeia(
    emitida, infra, pedir, consentir, apresentar, fintech
):
    pedido = pedir()
    recibo = consentir(pedido)
    ap = apresentar(pedido, recibo)
    ap["recibo"]["assinatura"] = assinar_consentimento(
        gerar_par_de_chaves(),
        chain_id=infra.cliente.chain_id,
        contrato=infra.consentimentos.endereco,
        titular=recibo["holder"],
        verificador=fintech.did,
        hash_recibo=recibos.hash_recibo(recibo),
        valido_ate=recibo["valido_ate"],
    )
    resultado = fintech.verificar(ap)
    assert not resultado.valido and resultado.codigo == v.CONSENTIMENTO_CADEIA
    assert "InvalidSignature" in resultado.motivo


def test_recibo_reaproveitado_dentro_do_prazo(emitida, pedir, consentir, apresentar, fintech):
    """Um recibo vigente cobre novos pedidos do mesmo verificador e finalidade."""
    primeiro = pedir()
    consentir(primeiro)
    assert fintech.verificar(apresentar(primeiro)).valido
    segundo = pedir()
    assert fintech.verificar(apresentar(segundo)).valido  # sem novo consentimento
