"""Resolução de DID: todo endereço válido resolve (did:ethr), mas os metadados
distinguem um DID sem nenhuma alteração no registro de um DID com histórico."""

from __future__ import annotations

from ssi_poc4.identity.keys import gerar_par_de_chaves


def test_resolucao_indica_se_o_did_tem_historico(registro, sessao, guardioes, ativar_guardioes):
    qualquer = f"did:ethr:{gerar_par_de_chaves().endereco}"
    assert registro.resolver(qualquer)["didDocumentMetadata"]["changedBlock"] == 0
    assert registro.resolver(sessao.carteira.did)["didDocumentMetadata"]["changedBlock"] == 0

    ativar_guardioes(sessao, guardioes)
    meta = registro.resolver(sessao.carteira.did)["didDocumentMetadata"]
    assert meta["changedBlock"] > 0 and meta["guardians"]
