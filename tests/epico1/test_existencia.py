"""US01 - Existência: identidade criada localmente, sem transação e sem terceiros.

Critérios:
- par de chaves secp256k1 gerado localmente e DID ``did:ethr`` derivado;
- criação sem transação na cadeia e sem intervenção de terceiros;
- endereço do DID corresponde à chave pública gerada.
"""

from __future__ import annotations

import socket

import pytest
from eth_account import Account
from eth_utils import keccak, to_checksum_address

from ssi_poc4.identity import did as did_mod
from ssi_poc4.identity.keys import (
    SECP256K1_N,
    ChaveInvalida,
    ParDeChaves,
    gerar_par_de_chaves,
    verificar_assinatura,
)
from ssi_poc4.identity.wallet_store import SessaoCarteira

# Parâmetros da curva secp256k1: y^2 = x^3 + 7 (mod p)
P = 2**256 - 2**32 - 977


def test_gera_par_secp256k1_valido():
    par = gerar_par_de_chaves()
    k = int.from_bytes(par.chave_privada, "big")
    assert len(par.chave_privada) == 32 and 1 <= k < SECP256K1_N

    pub = par.chave_publica
    assert len(pub) == 64
    x, y = int.from_bytes(pub[:32], "big"), int.from_bytes(pub[32:], "big")
    assert (y * y - (x * x * x + 7)) % P == 0, "a chave pública deve estar na curva secp256k1"


def test_chaves_sao_unicas_e_privada_nao_aparece_no_repr():
    pares = {gerar_par_de_chaves().chave_privada for _ in range(20)}
    assert len(pares) == 20
    par = gerar_par_de_chaves()
    assert par.chave_privada.hex() not in repr(par)


@pytest.mark.parametrize("ruim", [b"\x00" * 32, SECP256K1_N.to_bytes(32, "big"), b"\x01" * 31])
def test_chave_fora_da_curva_e_rejeitada(ruim):
    with pytest.raises(ChaveInvalida):
        ParDeChaves(ruim)


def test_did_ethr_derivado_do_endereco():
    par = gerar_par_de_chaves()
    did = did_mod.did_de_chaves(par)
    assert did == f"did:ethr:{par.endereco}"
    assert did_mod.endereco_do_did(did) == par.endereco
    assert str(did_mod.analisar(did)) == did


def test_endereco_do_did_corresponde_a_chave_publica():
    par = gerar_par_de_chaves()
    esperado = to_checksum_address(keccak(par.chave_publica)[-20:])
    assert did_mod.endereco_do_did(did_mod.did_de_chaves(par)) == esperado
    # Conferência independente com o eth-account
    assert Account.from_key(par.chave_privada).address == esperado


def test_assinatura_do_titular_e_verificavel_pelo_endereco_do_did():
    par, outro = gerar_par_de_chaves(), gerar_par_de_chaves()
    endereco = did_mod.endereco_do_did(did_mod.did_de_chaves(par))
    assinatura = par.assinar(b"challenge-123")
    assert verificar_assinatura(b"challenge-123", assinatura, endereco)
    assert not verificar_assinatura(b"challenge-124", assinatura, endereco)
    assert not verificar_assinatura(b"challenge-123", assinatura, outro.endereco)


@pytest.mark.parametrize(
    "texto",
    [
        "",
        "did:ethr:",
        "did:web:exemplo.com",
        "did:ethr:0x123",
        "did:ethr:0xZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ",
        "did:ethr:0x" + "a" * 41,
    ],
)
def test_did_mal_formado_e_rejeitado(texto):
    with pytest.raises(did_mod.DIDInvalido):
        did_mod.analisar(texto)


def test_did_com_rede_e_aceito():
    par = gerar_par_de_chaves()
    did = did_mod.did_de_chaves(par, rede="0x7a69")
    assert did == f"did:ethr:0x7a69:{par.endereco}"
    assert did_mod.endereco_do_did(did) == par.endereco


def test_criacao_nao_usa_rede(monkeypatch, caminho_carteira, senha):
    """Nenhuma conexão de rede é aberta ao criar a identidade (sem terceiros)."""

    def proibido(*_a, **_k):
        raise AssertionError("a criação da identidade tentou acessar a rede")

    monkeypatch.setattr(socket.socket, "connect", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)
    sessao = SessaoCarteira.criar(senha, caminho_carteira)
    assert sessao.carteira.did.startswith("did:ethr:0x")
    assert caminho_carteira.is_file()


def test_criacao_nao_gera_transacao(cliente, registro, caminho_carteira, senha):
    bloco_antes = cliente.w3.eth.block_number
    sessao = SessaoCarteira.criar(senha, caminho_carteira)
    did = sessao.carteira.did
    endereco = did_mod.endereco_do_did(did)

    assert cliente.w3.eth.block_number == bloco_antes
    assert cliente.w3.eth.get_transaction_count(endereco) == 0
    assert cliente.saldo(endereco) == 0, "o DID existe sem precisar de gás"

    # Mesmo sem transação, o DID já é resolvível: o dono padrão é o próprio endereço.
    resolucao = registro.resolver(did)
    assert resolucao["didDocumentMetadata"]["deactivated"] is False
    vm = resolucao["didDocument"]["verificationMethod"][0]
    assert vm["blockchainAccountId"].endswith(endereco)
