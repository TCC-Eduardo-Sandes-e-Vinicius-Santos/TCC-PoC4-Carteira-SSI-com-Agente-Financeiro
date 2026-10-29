"""US08 - Verificação pelo verificador (Provabilidade parcial).

Critérios:
- checa assinatura do emissor, emissor registrado, validade, revogação, hash de cada
  disclosure, consentimento e challenge assinado pelo titular;
- qualquer falha rejeita a apresentação com o motivo indicado;
- apresentação reutilizada com challenge antigo é rejeitada.
"""

from __future__ import annotations

import copy

import pytest

from ssi_poc4.credentials import holder, sd
from ssi_poc4.credentials import verifier as v
from ssi_poc4.credentials.verifier import Verificador
from ssi_poc4.identity import recovery
from ssi_poc4.identity.keys import gerar_par_de_chaves

DIA = 86400


def _recusa(fintech, apresentacao, codigo):
    resultado = fintech.verificar(apresentacao)
    assert not resultado.valido, "deveria ter sido recusada"
    assert resultado.codigo == codigo, f"{resultado.codigo}: {resultado.motivo}"
    assert resultado.motivo and resultado.atributos == {}
    return resultado


def test_apresentacao_valida_passa_por_todas_as_etapas(emitida, fintech, apresentar):
    resultado = fintech.verificar(apresentar(["maior_de_18", "renda_faixa"]))
    assert resultado.valido, resultado.motivo
    assert resultado.etapas == [
        v.FORMATO,
        v.CHALLENGE,
        v.ASSINATURA_EMISSOR,
        v.EMISSOR_NAO_REGISTRADO,
        v.VALIDADE,
        v.REVOGADA,
        v.DISCLOSURE,
        v.CONSENTIMENTO,
        v.TITULAR,
        v.CONSENTIMENTO_CADEIA,
        v.AUDITORIA,
    ]
    assert resultado.hash_credencial == emitida.hash


# -- Challenge ------------------------------------------------------------------
def test_reutilizar_apresentacao_e_rejeitado(emitida, fintech, apresentar):
    ap = apresentar(["maior_de_18"])
    assert fintech.verificar(ap).valido
    _recusa(fintech, ap, v.CHALLENGE)


def test_challenge_inventado_e_rejeitado(emitida, fintech, apresentar):
    ap = apresentar(["maior_de_18"])
    ap["vinculo"]["nonce"] = sd.gerar_sal()
    _recusa(fintech, ap, v.CHALLENGE)


def test_challenge_expirado(emitida, fintech, apresentar, infra):
    ap = apresentar(["maior_de_18"])
    infra.cliente.avancar_tempo(v.PRAZO_PEDIDO + 1)
    _recusa(fintech, ap, v.CHALLENGE)


def test_apresentacao_para_outro_verificador(emitida, infra, sessao, fintech, consentir):
    outra = Verificador(gerar_par_de_chaves(), infra)
    pedido = outra.criar_pedido(["maior_de_18"], "análise de crédito").para_dict()
    consentir(pedido)
    ap = holder.criar_apresentacao(sessao.carteira, emitida.id, ["maior_de_18"], pedido)
    fintech._pendentes[pedido["nonce"]] = outra._pendentes[pedido["nonce"]]  # vazamento do nonce
    _recusa(fintech, ap, v.CHALLENGE)


# -- Emissor ------------------------------------------------------------------
def test_credencial_adulterada_e_rejeitada(emitida, fintech, apresentar):
    ap = apresentar(["maior_de_18"])
    ap["credencial"]["validUntil"] = "2099-01-01T00:00:00Z"
    _recusa(fintech, ap, v.ASSINATURA_EMISSOR)


def test_assinatura_do_emissor_falsificada(emitida, fintech, apresentar):
    ap = apresentar(["maior_de_18"])
    ap["credencial"]["proof"]["signature"] = gerar_par_de_chaves().assinar(
        bytes.fromhex(emitida.hash[2:])
    )
    _recusa(fintech, ap, v.ASSINATURA_EMISSOR)


def test_credencial_nao_ancorada(emitida, fintech, apresentar):
    ap = apresentar(["maior_de_18"])
    ap["credencial"]["_sd"] = sorted([*ap["credencial"]["_sd"], sd.digest("extra")])
    _recusa(fintech, ap, v.ASSINATURA_EMISSOR)


def test_emissor_fora_do_registro(emitida, fintech, apresentar, infra, banco):
    infra.emissores.remover(banco.did)
    _recusa(fintech, apresentar(["maior_de_18"]), v.EMISSOR_NAO_REGISTRADO)


# -- Validade e revogação ------------------------------------------------------
def test_credencial_expirada(emitida, fintech, apresentar, infra, banco):
    infra.cliente.avancar_tempo(banco.validade_dias * DIA + 1)
    _recusa(fintech, apresentar(["maior_de_18"]), v.VALIDADE)


def test_credencial_revogada(emitida, fintech, apresentar, banco):
    banco.revogar(emitida.hash)
    resultado = _recusa(fintech, apresentar(["maior_de_18"]), v.REVOGADA)
    assert "revogada" in resultado.motivo


def test_so_o_emissor_revoga(emitida, infra):
    from ssi_poc4.chain.client import TransacaoRevertida

    with pytest.raises(TransacaoRevertida, match="NotIssuerController"):
        infra.status.revogar(emitida.hash, gerar_par_de_chaves())


# -- Disclosures ----------------------------------------------------------------
def test_disclosure_forjada(emitida, fintech, apresentar):
    ap = apresentar(["renda_faixa"])
    sal, nome, _ = sd.ler_disclosure(ap["disclosures"][0])
    ap["disclosures"] = [sd.criar_disclosure(nome, "10k_mais", sal)]
    _recusa(fintech, ap, v.DISCLOSURE)


def test_disclosure_repetida(emitida, fintech, apresentar):
    ap = apresentar(["renda_faixa"])
    ap["disclosures"] = ap["disclosures"] * 2
    _recusa(fintech, ap, v.DISCLOSURE)


# -- Consentimento ------------------------------------------------------------
def test_atributo_nao_solicitado(emitida, sessao, fintech, consentir):
    pedido = fintech.criar_pedido(["maior_de_18"], "análise de crédito").para_dict()
    consentir(pedido)
    ap = holder.criar_apresentacao(sessao.carteira, emitida.id, ["maior_de_18"], pedido)
    # A carteira não entregaria o CPF; aqui um intermediário o acrescenta à apresentação.
    ap["disclosures"].append(holder.disclosures_por_nome(sessao.carteira, emitida.id)["cpf"])
    resultado = _recusa(fintech, ap, v.CONSENTIMENTO)
    assert "cpf" in resultado.motivo


def test_finalidade_diferente(emitida, sessao, fintech, consentir):
    pedido = fintech.criar_pedido(["maior_de_18"], "análise de crédito").para_dict()
    outra_finalidade = {**pedido, "finalidade": "marketing"}
    consentir(outra_finalidade)
    ap = holder.criar_apresentacao(sessao.carteira, emitida.id, ["maior_de_18"], outra_finalidade)
    _recusa(fintech, ap, v.CONSENTIMENTO)


def test_consulta_de_consentimento_externa(emitida, fintech, apresentar):
    """Ponto de extensão do Épico 3 (ConsentRegistry): sem recibo vigente, recusa."""
    fintech.consulta_consentimento = lambda ap, pedido: "Sem recibo de consentimento vigente."
    resultado = _recusa(fintech, apresentar(["maior_de_18"]), v.CONSENTIMENTO)
    assert "recibo" in resultado.motivo


# -- Titular ------------------------------------------------------------------
def test_vinculo_assinado_por_outra_chave(emitida, fintech, apresentar):
    ap = apresentar(["maior_de_18"])
    corpo = {k: x for k, x in ap["vinculo"].items() if k != "signature"}
    ap["vinculo"]["signature"] = gerar_par_de_chaves().assinar(sd.canonico(corpo))
    _recusa(fintech, ap, v.TITULAR)


def test_trocar_disclosures_depois_de_assinar(emitida, sessao, fintech, consentir):
    pedido = fintech.criar_pedido(["maior_de_18", "renda_faixa"], "análise de crédito").para_dict()
    consentir(pedido)
    ap = holder.criar_apresentacao(sessao.carteira, emitida.id, ["maior_de_18"], pedido)
    outra = holder.disclosures_por_nome(sessao.carteira, emitida.id)["renda_faixa"]
    ap["disclosures"] = [*ap["disclosures"], outra]  # intermediário acrescenta atributo
    _recusa(fintech, ap, v.TITULAR)


def test_credencial_roubada_sem_a_chave_do_titular(emitida, sessao, infra, fintech, consentir):
    """Quem copia credencial e disclosures, mas não tem a chave, não se passa pelo titular."""
    from ssi_poc4.identity.wallet_store import nova_carteira

    ladrao = nova_carteira()
    ladrao.credenciais = copy.deepcopy(sessao.carteira.credenciais)
    ladrao.disclosures = copy.deepcopy(sessao.carteira.disclosures)
    pedido = fintech.criar_pedido(["maior_de_18"], "análise de crédito").para_dict()
    consentir(pedido)  # o titular consentiu; o ladrão copia também os recibos
    ladrao.consentimentos = copy.deepcopy(sessao.carteira.consentimentos)
    ap = holder.criar_apresentacao(ladrao, emitida.id, ["maior_de_18"], pedido)
    _recusa(fintech, ap, v.TITULAR)


def test_did_do_titular_desativado(emitida, sessao, infra, fintech, apresentar):
    ap = apresentar(["maior_de_18"])
    infra.registro_did.desativar(sessao.carteira.did, sessao.carteira.par_de_chaves())
    resultado = _recusa(fintech, ap, v.TITULAR)
    assert "desativado" in resultado.motivo


def test_rotacao_de_chave_do_titular_continua_valida(emitida, sessao, infra, fintech, apresentar):
    recovery.agendar_rotacao(sessao, infra.registro_did)
    infra.cliente.avancar_tempo(infra.registro_did.owner_delay + 1)
    recovery.concluir_rotacao(sessao, infra.registro_did)
    assert fintech.verificar(apresentar(["maior_de_18"])).valido


def test_formato_desconhecido(fintech):
    _recusa(fintech, {"type": "outra coisa"}, v.FORMATO)
    _recusa(fintech, {"type": holder.TIPO_APRESENTACAO, "credencial": {}}, v.FORMATO)


@pytest.mark.parametrize(
    ("atributos", "finalidade"), [([], "x"), (["salario"], "x"), (["cpf"], " ")]
)
def test_pedido_invalido(fintech, atributos, finalidade):
    with pytest.raises(ValueError):
        fintech.criar_pedido(atributos, finalidade)
