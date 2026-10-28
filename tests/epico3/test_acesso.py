"""US03 - Acesso aos próprios dados.

Critérios:
- a carteira lista todos os atributos e credenciais do titular;
- cada acesso aparece no histórico, com verificador, finalidade e data;
- o histórico local é consistente com os hashes do AuditLog.
"""

from __future__ import annotations

from ssi_poc4.consent import auditoria
from ssi_poc4.credentials import schema
from ssi_poc4.privacy.export import meus_dados


def test_lista_todos_os_atributos_e_credenciais(sessao, emitida):
    sessao.carteira.definir_atributo("apelido", "Jo")
    sessao.carteira.ocultar_atributo("cpf")
    dados = meus_dados(sessao.carteira)
    nomes = {a["nome"] for a in dados["atributos"]}
    assert nomes == set(schema.ATRIBUTOS) | {"apelido"}, "ocultos também aparecem para o titular"
    assert [c["credencial"]["id"] for c in dados["credenciais"]] == [emitida.id]
    assert dados["credenciais"][0]["disclosures"] == emitida.disclosures


def test_cada_acesso_aparece_com_verificador_finalidade_e_data(sessao, fintech, fluxo):
    fluxo(["maior_de_18"])
    linhas = auditoria.conferir(sessao.carteira, fintech.infra.auditoria)
    assert len(linhas) == 1
    linha = linhas[0]
    assert linha["verificador"] == fintech.did
    assert linha["finalidade"] == "análise de crédito"
    assert linha["atributos"] == ["maior_de_18"]
    assert linha["data"].endswith("Z")


def test_historico_consistente_com_o_auditlog(sessao, infra, fluxo):
    for atributos in (["maior_de_18"], ["renda_faixa"], ["cpf", "maior_de_18"]):
        assert fluxo(atributos)[1].valido
    linhas = auditoria.conferir(sessao.carteira, infra.auditoria)
    assert len(linhas) == 3 and all(x["integro"] and x["na_cadeia"] for x in linhas)
    assert {x["hash"] for x in linhas} <= {e["hash"] for e in infra.auditoria.eventos()}
