"""US24 - Meus dados e exportação completa (PPSI 25.4, 19.2).

Critérios:
- a tela "Meus dados" lista atributos, credenciais, recibos e histórico de acessos;
- exibe, por operação, finalidade, forma e prazo de retenção (registro-de-operacoes.yaml);
- a exportação gera JSON (modelo W3C VC 2.0) e/ou arquivo cifrado, gratuitamente;
- a exportação contém todos os dados exibidos na tela.
"""

from __future__ import annotations

import json

from ssi_poc4.identity.wallet_store import SessaoCarteira, ler_cabecalho
from ssi_poc4.privacy.export import exportar_json, meus_dados, operacoes_de_tratamento


def test_lista_atributos_credenciais_recibos_e_acessos(sessao, fluxo):
    fluxo()
    dados = meus_dados(sessao.carteira)
    assert dados["atributos"] and dados["credenciais"]
    assert len(dados["consentimentos"]) == 1 and dados["consentimentos"][0]["status"] == "vigente"
    assert len(dados["acessos"]) == 1 and dados["acessos"][0]["evento"]["verificador"]


def test_finalidade_forma_e_retencao_por_operacao():
    ops = {op["id"]: op for op in operacoes_de_tratamento()}
    assert {"OP-01", "OP-02", "OP-03", "OP-04", "OP-05"} <= set(ops)
    for op in ops.values():
        assert op["finalidade"] and op["hipotese_legal"] and op["retencao"]


def test_exportacao_contem_tudo_o_que_a_tela_mostra(sessao, fluxo):
    fluxo()
    tela = meus_dados(sessao.carteira)
    exportado = json.loads(exportar_json(sessao.carteira))
    for chave, valor in tela.items():
        assert exportado[chave] == json.loads(json.dumps(valor)), chave


def test_credenciais_exportadas_no_modelo_w3c(sessao, emitida):
    exportado = json.loads(exportar_json(sessao.carteira))
    cred = exportado["credenciais"][0]["credencial"]
    assert cred["@context"][0] == "https://www.w3.org/ns/credentials/v2"
    assert "VerifiableCredential" in cred["type"]
    assert exportado["credenciais"][0]["disclosures"] == emitida.disclosures


def test_json_legivel_sem_segredos_e_cifrado_completo(sessao, emitida):
    texto = exportar_json(sessao.carteira).decode()
    assert sessao.carteira.chave_privada[2:] not in texto
    assert sessao.carteira.segredo_totp not in texto
    cifrado = sessao.exportar("Exporta-Completa#2026")  # inclui a chave, cifrado (US05)
    assert ler_cabecalho(cifrado)["tipo"] == "exportacao"
    copia = SessaoCarteira.importar(
        cifrado, "Exporta-Completa#2026", sessao.caminho.with_name("x.enc.json")
    )
    assert copia.carteira.chave_privada == sessao.carteira.chave_privada
