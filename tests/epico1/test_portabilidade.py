"""US05 - Portabilidade: a identidade sai do dispositivo e funciona em outro.

Critérios:
- exportação em arquivo cifrado e importação numa instância limpa;
- após a importação, DID e credenciais são os mesmos;
- o DID é resolvível por qualquer verificador a partir da cadeia, sem o emissor.
"""

from __future__ import annotations

import json

import pytest

from ssi_poc4.chain.client import ClienteCadeia
from ssi_poc4.chain.deploy import contrato_em
from ssi_poc4.chain.did_registry import RegistroDID
from ssi_poc4.identity import recovery
from ssi_poc4.identity.keys import verificar_assinatura
from ssi_poc4.identity.wallet_store import (
    ArquivoInvalido,
    CarteiraExistente,
    SenhaIncorreta,
    SessaoCarteira,
    ler_cabecalho,
)

SENHA_EXPORTACAO = "Exporta-Segura#2026"
CREDENCIAL = {
    "@context": ["https://www.w3.org/ns/credentials/v2"],
    "type": ["VerifiableCredential", "KYCFinanceiroCredential"],
    "id": "urn:uuid:00000000-0000-4000-8000-000000000001",
    "_sd": ["digest-a", "digest-b"],
}


@pytest.fixture
def sessao_completa(sessao):
    c = sessao.carteira
    c.definir_atributo("renda_faixa", "5k_10k")
    c.definir_atributo("maior_de_18", True)
    c.ocultar_atributo("maior_de_18")
    c.credenciais.append(CREDENCIAL)
    c.disclosures[CREDENCIAL["id"]] = [["sal", "renda_faixa", "5k_10k"]]
    sessao.salvar()
    return sessao


def test_exporta_e_importa_em_instancia_limpa(sessao_completa, tmp_path, totp):
    exportado = sessao_completa.exportar(SENHA_EXPORTACAO)
    destino = tmp_path / "outro-dispositivo" / "carteira.enc.json"
    assert not destino.parent.exists()

    importada = SessaoCarteira.importar(
        exportado, SENHA_EXPORTACAO, destino, nova_senha="Novo-Disp#2026xy"
    )
    reaberta = SessaoCarteira.abrir("Novo-Disp#2026xy", totp(importada), destino)

    original, copia = sessao_completa.carteira, reaberta.carteira
    assert copia.did == original.did
    assert copia.chave_privada == original.chave_privada
    assert copia.credenciais == original.credenciais == [CREDENCIAL]
    assert copia.disclosures == original.disclosures
    assert copia.atributos == original.atributos
    assert copia.atributos["maior_de_18"]["oculto"] is True, (
        "preferências de ocultação viajam juntas"
    )


def test_arquivo_exportado_e_cifrado(sessao_completa):
    exportado = sessao_completa.exportar(SENHA_EXPORTACAO)
    cab = ler_cabecalho(exportado)
    assert cab["tipo"] == "exportacao" and cab["cifra"]["nome"] == "AES-256-GCM"
    texto = exportado.decode()
    for segredo in (sessao_completa.carteira.chave_privada[2:], "5k_10k", "renda_faixa"):
        assert segredo not in texto


def test_exportacao_nao_abre_como_carteira(sessao_completa, tmp_path, totp):
    arquivo = tmp_path / "export.enc.json"
    arquivo.write_bytes(sessao_completa.exportar(SENHA_EXPORTACAO))
    with pytest.raises(ArquivoInvalido):
        SessaoCarteira.abrir(SENHA_EXPORTACAO, totp(sessao_completa), arquivo)


def test_senha_de_exportacao_errada(sessao_completa, tmp_path):
    exportado = sessao_completa.exportar(SENHA_EXPORTACAO)
    with pytest.raises(SenhaIncorreta):
        SessaoCarteira.importar(exportado, "Senha-Errada#2026", tmp_path / "c.enc.json")
    assert not (tmp_path / "c.enc.json").exists()


def test_importacao_nao_sobrescreve_carteira_existente(sessao_completa):
    exportado = sessao_completa.exportar(SENHA_EXPORTACAO)
    with pytest.raises(CarteiraExistente):
        SessaoCarteira.importar(exportado, SENHA_EXPORTACAO, sessao_completa.caminho)


def test_did_resolvivel_por_qualquer_verificador(cliente, registro, sessao, artefatos):
    """O verificador conhece só o endereço público do DIDRegistry: nenhum emissor existe."""
    did = sessao.carteira.did
    verificador = RegistroDID(
        ClienteCadeia(cliente.w3), contrato_em(cliente, "DIDRegistry", registro.endereco, artefatos)
    )
    doc = verificador.resolver(did)
    assert doc["didDocument"]["id"] == did
    assert json.loads(json.dumps(doc)) == doc, "resultado serializável (did+json)"

    # Prova de controle: assinatura do titular confere com o método do documento.
    conta = doc["didDocument"]["verificationMethod"][0]["blockchainAccountId"].split(":")[-1]
    assinatura = sessao.carteira.par_de_chaves().assinar(b"nonce-verificador")
    assert verificar_assinatura(b"nonce-verificador", assinatura, conta)


def test_carteira_importada_continua_controlando_o_did(registro, sessao, tmp_path, totp):
    """Depois da rotação, a carteira importada em outro dispositivo segue no controle."""
    recovery.agendar_rotacao(sessao, registro)
    registro.cliente.avancar_tempo(registro.owner_delay + 1)
    recovery.concluir_rotacao(sessao, registro)

    destino = tmp_path / "novo" / "carteira.enc.json"
    importada = SessaoCarteira.importar(
        sessao.exportar(SENHA_EXPORTACAO), SENHA_EXPORTACAO, destino
    )

    doc = registro.resolver(importada.carteira.did)["didDocument"]
    conta = doc["verificationMethod"][0]["blockchainAccountId"].split(":")[-1]
    assert conta == importada.carteira.endereco_controlador
    assinatura = importada.carteira.par_de_chaves().assinar(b"desafio")
    assert verificar_assinatura(b"desafio", assinatura, conta)
