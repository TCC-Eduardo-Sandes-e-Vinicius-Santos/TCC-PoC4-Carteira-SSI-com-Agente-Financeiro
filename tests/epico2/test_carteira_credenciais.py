"""A credencial na carteira do titular: recebimento, origem dos atributos e portabilidade."""

from __future__ import annotations

import pytest

from ssi_poc4.credentials import holder, sd
from ssi_poc4.credentials.holder import ErroCarteiraCredencial
from ssi_poc4.identity.keys import gerar_par_de_chaves
from ssi_poc4.identity.wallet_store import SessaoCarteira

SENHA_EXP = "Exporta-Segura#2026"


def test_atributos_vem_da_credencial_com_origem(sessao, emitida, senha, totp):
    reaberta = SessaoCarteira.abrir(senha, totp(sessao), sessao.caminho)
    attrs = reaberta.carteira.atributos
    assert attrs["renda_faixa"]["valor"] == "3k_5k"
    assert attrs["maior_de_18"]["valor"] is True
    assert all(a["origem"] == emitida.id for a in attrs.values())
    assert reaberta.carteira.disclosures[emitida.id] == emitida.disclosures
    assert any(e["tipo"] == "credencial_recebida" for e in reaberta.carteira.historico)


def test_credencial_de_outro_titular_e_recusada(banco, sessao, dados_kyc):
    outro = f"did:ethr:{gerar_par_de_chaves().endereco}"
    with pytest.raises(ErroCarteiraCredencial, match="outro DID"):
        holder.armazenar_credencial(sessao, banco.emitir(outro, dados_kyc))


def test_disclosure_adulterada_na_entrega_e_recusada(banco, sessao, dados_kyc):
    entrega = banco.emitir(sessao.carteira.did, dados_kyc).para_entrega()
    entrega["disclosures"][0] = sd.criar_disclosure("cpf", "123.456.789-09")
    with pytest.raises(ErroCarteiraCredencial, match="não corresponde"):
        holder.armazenar_credencial(sessao, entrega)
    assert sessao.carteira.credenciais == []


def test_ocultar_preserva_o_estado_ao_receber_nova_credencial(banco, sessao, emitida, dados_kyc):
    sessao.carteira.ocultar_atributo("cpf")
    holder.armazenar_credencial(sessao, banco.emitir(sessao.carteira.did, dados_kyc))
    assert sessao.carteira.atributos["cpf"]["oculto"] is True


def test_remover_credencial_remove_atributos_e_disclosures(sessao, emitida):
    holder.remover_credencial(sessao.carteira, emitida.id)
    assert sessao.carteira.credenciais == [] and emitida.id not in sessao.carteira.disclosures
    assert sessao.carteira.atributos == {}


def test_credencial_viaja_na_exportacao_e_continua_verificavel(
    sessao, emitida, fintech, tmp_path, totp, consentir
):
    destino = tmp_path / "outro" / "carteira.enc.json"
    importada = SessaoCarteira.importar(sessao.exportar(SENHA_EXP), SENHA_EXP, destino)
    pedido = fintech.criar_pedido(["maior_de_18"], "análise de crédito").para_dict()
    consentir(pedido, carteira=importada.carteira)
    ap = holder.criar_apresentacao(importada.carteira, emitida.id, ["maior_de_18"], pedido)
    assert fintech.verificar(ap).valido


def test_infraestrutura_reaproveitada_em_no_persistente(artefatos):
    """Com nó persistente, os três contratos são reaproveitados entre reinícios."""
    from ssi_poc4.chain.client import ClienteCadeia, conectar
    from ssi_poc4.chain.deploy import obter_infraestrutura

    class _RPC(ClienteCadeia):
        eh_eth_tester = False

    cliente = _RPC(conectar("eth-tester"))
    a = obter_infraestrutura(cliente, artefatos=artefatos)
    b = obter_infraestrutura(cliente, artefatos=artefatos)
    assert (a.registro_did.endereco, a.emissores.endereco, a.status.endereco) == (
        b.registro_did.endereco,
        b.emissores.endereco,
        b.status.endereco,
    )
    assert a.status.contrato.functions.dids().call() == a.registro_did.endereco
