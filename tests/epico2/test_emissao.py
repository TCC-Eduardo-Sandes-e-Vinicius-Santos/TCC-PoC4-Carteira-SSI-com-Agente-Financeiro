"""US06 - Emissão de credencial verificável (Interoperabilidade, Provabilidade parcial).

Critérios:
- modelo W3C VC 2.0 (``@context`` v2, ``type``, ``issuer``, ``holder``, ``validFrom``,
  ``validUntil`` e ``proof``);
- cada atributo vira disclosure ``[salt, nome, valor]`` (array JSON em base64url,
  sal aleatório de 16 bytes); a credencial só tem os digests em ``_sd``;
- o digest confere com os vetores de exemplo do SD-JWT (RFC 9901);
- o hash da credencial é ancorado em ``CredentialStatus``;
- o emissor consta no ``IssuerRegistry``; credenciais de emissores não registrados
  são rejeitadas na verificação.
"""

from __future__ import annotations

import json

import pytest

from ssi_poc4.chain.client import TransacaoRevertida
from ssi_poc4.credentials import schema, sd
from ssi_poc4.credentials.issuer import Emissor
from ssi_poc4.credentials.verifier import EMISSOR_NAO_REGISTRADO
from ssi_poc4.identity.keys import gerar_par_de_chaves, verificar_assinatura

# RFC 9901 (SD-JWT), seções 4.2.1, 4.2.3 e 5.1: (sal, nome, valor, disclosure, digest)
VETORES_RFC9901 = [
    (
        "_26bc4LT-ac6q2KI6cBW5es",
        "family_name",
        "Möbius",
        "WyJfMjZiYzRMVC1hYzZxMktJNmNCVzVlcyIsICJmYW1pbHlfbmFtZSIsICJNw7ZiaXVzIl0",
        "X9yH0Ajrdm1Oij4tWso9UzzKJvPoDxwmuEcO3XAdRC0",
    ),
    (
        "2GLC42sKQveCfGfryNRN9w",
        "given_name",
        "John",
        "WyIyR0xDNDJzS1F2ZUNmR2ZyeU5STjl3IiwgImdpdmVuX25hbWUiLCAiSm9obiJd",
        "jsu9yVulwQQlhFlM_3JlzMaSFzglhQG0DpfayQwLUK4",
    ),
    (
        "eluV5Og3gSNII8EYnsxA_A",
        "family_name",
        "Doe",
        "WyJlbHVWNU9nM2dTTklJOEVZbnN4QV9BIiwgImZhbWlseV9uYW1lIiwgIkRvZSJd",
        "TGf4oLbgwd5JQaHyKVQZU9UdGE0w5rtDsrZzfUaomLo",
    ),
]


@pytest.mark.parametrize(("sal", "nome", "valor", "disclosure", "esperado"), VETORES_RFC9901)
def test_digest_confere_com_vetores_da_rfc9901(sal, nome, valor, disclosure, esperado):
    assert sd.criar_disclosure(nome, valor, sal) == disclosure
    assert sd.digest(disclosure) == esperado
    assert sd.ler_disclosure(disclosure) == (sal, nome, valor)


def test_modelo_w3c_vc_2(emitida, banco, sessao):
    c = emitida.credencial
    assert c["@context"][0] == "https://www.w3.org/ns/credentials/v2"
    assert c["type"] == ["VerifiableCredential", "KYCFinanceiroCredential"]
    assert c["issuer"] == banco.did and c["holder"] == sessao.carteira.did
    assert c["credentialSubject"] == {"id": sessao.carteira.did}
    assert c["validFrom"].endswith("Z") and c["validUntil"] > c["validFrom"]
    assert c["id"].startswith("urn:uuid:")
    prova = c["proof"]
    assert prova["type"] == "PoC4Secp256k1Signature2026"
    assert prova["verificationMethod"] == f"{banco.did}#controller"
    assert verificar_assinatura(
        bytes.fromhex(emitida.hash[2:]), prova["signature"], banco.chave.endereco
    )


def test_cada_atributo_vira_disclosure_com_sal_de_16_bytes(emitida):
    nomes = []
    for disclosure in emitida.disclosures:
        assert "=" not in disclosure, "base64url sem preenchimento"
        sal, nome, _ = sd.ler_disclosure(disclosure)
        assert len(sd.de_b64url(sal)) == 16
        nomes.append(nome)
    assert sorted(nomes) == sorted(schema.ATRIBUTOS)


def test_credencial_contem_apenas_digests(emitida, dados_kyc):
    c = emitida.credencial
    assert c["_sd_alg"] == "sha-256"
    assert c["_sd"] == sorted(sd.digest(d) for d in emitida.disclosures)
    texto = json.dumps(c, ensure_ascii=False)
    for valor in ("Maria Sintética", "529.982.247-25", "1990-05-17", "3k_5k", "medio"):
        assert valor not in texto
    for nome in schema.ATRIBUTOS:
        assert nome not in texto, f"nem o nome do atributo {nome} aparece em claro"


def test_renda_exata_vira_faixa(emitida):
    valores = {sd.ler_disclosure(d)[1]: sd.ler_disclosure(d)[2] for d in emitida.disclosures}
    assert valores["renda_faixa"] == "3k_5k"
    assert "renda_mensal" not in valores
    assert 4200 not in valores.values()
    assert not any("4200" in str(sd.ler_disclosure(d)) for d in emitida.disclosures)


def test_hash_ancorado_em_credential_status(emitida, infra, banco):
    estado = infra.status.estado(emitida.hash)
    assert estado.ancorada and not estado.revogada
    assert estado.emissor == banco.chave.endereco and estado.assinante == banco.chave.endereco
    assert sd.hash_credencial(emitida.credencial) == emitida.hash


def test_emissor_descarta_os_sais(emitida, banco):
    registro = banco.emissoes[emitida.hash]
    guardado = json.dumps(registro.__dict__)
    for disclosure in emitida.disclosures:
        sal, _, _ = sd.ler_disclosure(disclosure)
        assert sal not in guardado and disclosure not in guardado
    assert "Maria" not in guardado


def test_emissor_nao_registrado_nao_ancora(infra, sessao, dados_kyc):
    pirata = Emissor(gerar_par_de_chaves(), infra)
    with pytest.raises(TransacaoRevertida) as exc:
        pirata.emitir(sessao.carteira.did, dados_kyc)
    assert exc.value.erro == "NotTrustedIssuer"


def test_so_quem_controla_o_did_do_banco_ancora(infra, banco):
    intruso = gerar_par_de_chaves()
    with pytest.raises(TransacaoRevertida, match="NotIssuerController"):
        infra.status.ancorar(banco.did, "0x" + "11" * 32, banco.agora() + 1000, intruso)


def test_so_o_administrador_gerencia_emissores(infra):
    with pytest.raises(TransacaoRevertida, match="NotAdmin"):
        infra.emissores.incluir(gerar_par_de_chaves().endereco, admin=gerar_par_de_chaves())


def test_credencial_de_emissor_removido_e_rejeitada(infra, banco, emitida, fintech, apresentar):
    assert fintech.verificar(apresentar(["maior_de_18"])).valido
    infra.emissores.remover(banco.did)
    resultado = fintech.verificar(apresentar(["maior_de_18"]))
    assert not resultado.valido and resultado.codigo == EMISSOR_NAO_REGISTRADO
    assert "IssuerRegistry" in resultado.motivo
