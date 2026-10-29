"""US17 - Nenhum dado pessoal na cadeia (Proteção).

Critérios:
- os contratos armazenam apenas DIDs, hashes, validades e flags de status;
- um teste automatizado varre eventos e *storage* e confirma a ausência de dados pessoais;
- a eliminação de dados é local, na carteira, sem depender de alteração na cadeia.

A varredura percorre o **banco de dados inteiro** do nó em memória (py-evm): todos os
nós das *tries* de estado e de *storage* dos contratos, blocos, transações e recibos
(com os eventos). Procura cada dado pessoal em texto, em hexadecimal, só os dígitos, e
também o keccak-256 e o sha-256 do valor (um hash sem sal de dado de baixa entropia
seria reversível por força bruta).
"""

from __future__ import annotations

import hashlib
import json
import re

import pytest
from eth_utils import keccak

from ssi_poc4 import paths
from ssi_poc4.consent import recibos
from ssi_poc4.credentials import holder
from ssi_poc4.identity import mfa
from ssi_poc4.identity.wallet_store import SessaoCarteira

# Mesmos dados sintéticos de tests/epico4/conftest.py (DADOS_KYC)
DADOS_KYC = {
    "nome_completo": "Joana Sintética Ramos",
    "cpf": "111.444.777-35",
    "data_nascimento": "1992-11-03",
    "renda_faixa": "5k_10k",
    "score_faixa": "alto",
}

TIPOS_PERMITIDOS = re.compile(
    r"^(address|bool|bytes32|uint\d*|int\d*|address\[\]|struct [\w.]+|"
    r"mapping\(.+\)|enum [\w.]+)$"
)


def _variantes(valor) -> list[bytes]:
    texto = str(valor)
    formas = {texto, texto.lower(), re.sub(r"\D", "", texto)} - {""}
    saida: list[bytes] = []
    for f in formas:
        if len(f) < 4:
            continue
        b = f.encode()
        saida += [b, b.hex().encode(), keccak(b), hashlib.sha256(b).digest()]
    return saida


def _pii_do_titular(sessao) -> dict[str, list[bytes]]:
    valores = dict(DADOS_KYC)
    valores["data_nascimento_br"] = "03/11/1992"
    valores.update({f"cred_{k}": v["valor"] for k, v in sessao.carteira.atributos.items()})
    return {
        k: _variantes(v) for k, v in valores.items() if not isinstance(v, bool) and len(str(v)) >= 4
    }


def _banco_do_no(cliente) -> bytes:
    db = cliente.w3.provider.ethereum_tester.backend.chain.chaindb.db
    kv = getattr(db, "wrapped_db", db)
    kv = getattr(kv, "kv_store", kv)
    return b"".join(bytes(k) + bytes(v) for k, v in dict(kv).items())


# --------------------------------------------------------------------------- #
# 1. O que os contratos armazenam
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def layouts():
    import solcx

    fontes = {p.name: {"content": p.read_text()} for p in paths.contracts_dir().glob("*.sol")}
    saida = solcx.compile_standard(
        {
            "language": "Solidity",
            "sources": fontes,
            "settings": {
                "evmVersion": "paris",
                "outputSelection": {"*": {"*": ["storageLayout", "abi"]}},
            },
        },
        solc_version="0.8.24",
    )
    return {nome: dados for c in saida["contracts"].values() for nome, dados in c.items()}


def test_storage_so_tem_tipos_de_identificador_hash_validade_e_flag(layouts):
    contratos = 0
    for nome, dados in layouts.items():
        tipos = (dados["storageLayout"] or {}).get("types") or {}
        for t in tipos.values():
            assert TIPOS_PERMITIDOS.match(t["label"]), f"{nome}: tipo {t['label']} no storage"
            assert t["label"] not in ("string", "bytes"), f"{nome} guarda texto livre"
        contratos += bool(tipos)
    assert contratos >= 5


def test_eventos_sem_texto_livre(layouts):
    for nome, dados in layouts.items():
        for item in dados["abi"]:
            if item["type"] == "event":
                tipos = {i["type"] for i in item["inputs"]}
                assert not tipos & {"string", "bytes"}, f"{nome}.{item['name']}: {tipos}"


# --------------------------------------------------------------------------- #
# 2. Varredura do nó depois do fluxo completo (todos os épicos)
# --------------------------------------------------------------------------- #
def test_varredura_de_storage_eventos_e_transacoes(
    sessao, infra, banco, emitida, fluxo, pedir, consentir, apresentar, fintech, agente, guardioes
):
    from ssi_poc4.identity import recovery

    # Épicos 1-4: guardiões, credencial, consentimentos, auditoria, revogação, agente
    recovery.configurar_guardioes(sessao, infra.registro_did, [g.endereco for g in guardioes], 2)
    recibo, resultado = fluxo(["maior_de_18", "renda_faixa", "cpf", "nome_completo"])
    assert resultado.valido
    agente.responder("Sou Joana Sintética Ramos, CPF 111.444.777-35. Posso pedir crédito?")
    agente.responder("Confira meu nome completo e qual é o meu CPF?")
    recibos.revogar(sessao.carteira, recibos.hash_recibo(recibo), infra.consentimentos)
    banco.revogar(emitida.hash)

    blob = _banco_do_no(infra.cliente)
    assert len(blob) > 10_000, "a varredura deve cobrir o estado do nó"
    for nome, formas in _pii_do_titular(sessao).items():
        for forma in formas:
            assert forma not in blob, f"{nome} encontrado na cadeia ({forma[:24]!r})"
    # Disclosures (com sal) também não vão à cadeia
    for disclosures in sessao.carteira.disclosures.values():
        for d in disclosures:
            assert d.encode() not in blob


def test_controle_negativo_a_varredura_encontra_pii_plantada(infra):
    """Sem este controle, uma varredura quebrada passaria sempre."""
    w3 = infra.cliente.w3
    conta = w3.eth.accounts[0]
    w3.eth.send_transaction({"from": conta, "to": conta, "data": b"cpf 529.982.247-25".hex()})
    assert b"529.982.247-25" in _banco_do_no(infra.cliente)


@pytest.fixture
def guardioes():
    from ssi_poc4.identity.keys import gerar_par_de_chaves

    return [gerar_par_de_chaves() for _ in range(3)]


# --------------------------------------------------------------------------- #
# 3. Eliminação local, sem transação
# --------------------------------------------------------------------------- #
def test_eliminacao_de_dados_e_local_sem_transacao(sessao, infra, emitida, fluxo, senha):
    fluxo()
    sessao.salvar()
    bloco_antes = infra.cliente.w3.eth.block_number
    estado_antes = infra.cliente.w3.eth.get_block("latest")["stateRoot"]

    holder.remover_credencial(sessao.carteira, emitida.id)  # apaga credencial e atributos
    sessao.salvar()

    assert infra.cliente.w3.eth.block_number == bloco_antes
    assert infra.cliente.w3.eth.get_block("latest")["stateRoot"] == estado_antes
    codigo = mfa.codigo_atual(sessao.carteira.segredo_totp)
    reaberta = SessaoCarteira.abrir(senha, codigo, sessao.caminho)
    conteudo = json.dumps(reaberta.carteira.para_dict(), ensure_ascii=False)
    for valor in ("111.444.777-35", "Joana Sintética Ramos", "1992-11-03"):
        assert valor not in conteudo
    assert reaberta.carteira.credenciais == [] and reaberta.carteira.disclosures == {}
