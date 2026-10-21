"""Proteção (US17, parte do Épico 2): emissão, verificação, retificação e revogação não
gravam dado pessoal na cadeia; nem o DID do titular aparece no CredentialStatus.

Varre a entrada (``input``) e os logs de todas as transações depois de um ciclo
completo e confirma que valores, nomes de atributos, sais, disclosures e o endereço
do titular não aparecem, em bytes nem em texto hexadecimal.
"""

from __future__ import annotations

from ssi_poc4.credentials import holder, schema, sd


def _transacoes(w3):
    for numero in range(w3.eth.block_number + 1):
        for tx in w3.eth.get_block(numero, full_transactions=True)["transactions"]:
            yield tx, w3.eth.get_transaction_receipt(tx["hash"])


def _bytes_da_cadeia(w3) -> bytes:
    blob = bytearray()
    for tx, recibo in _transacoes(w3):
        blob += bytes(tx.get("input", tx.get("data", b"")))
        for log in recibo["logs"]:
            blob += bytes(log["data"]) + b"".join(bytes(t) for t in log["topics"])
    return bytes(blob)


def test_ciclo_de_credenciais_sem_dado_pessoal_na_cadeia(
    infra, banco, fintech, sessao, emitida, apresentar, dados_kyc
):
    assert fintech.verificar(apresentar(["maior_de_18", "renda_faixa"])).valido
    pedido = holder.solicitar_retificacao(sessao.carteira, emitida.id, {"score_faixa": "alto"})
    nova = banco.retificar(pedido)
    holder.armazenar_credencial(sessao, nova, substitui=emitida.id)
    banco.revogar(nova.hash)

    blob = _bytes_da_cadeia(infra.cliente.w3)
    proibidos = [str(v) for v in dados_kyc.values()] + list(schema.ATRIBUTOS) + ["3k_5k", "alto"]
    for credencial in (emitida, nova):
        for disclosure in credencial.disclosures:
            sal, _, _ = sd.ler_disclosure(disclosure)
            proibidos += [disclosure, sal]
    for item in proibidos:
        dado = item.encode()
        assert dado not in blob and dado.hex().encode() not in blob, f"{item!r} na cadeia"


def test_credential_status_nao_recebe_o_titular(infra, banco, sessao, emitida):
    """A âncora não leva o endereço do titular (evita ligar o DID à credencial on-chain)."""
    titular = bytes.fromhex(sessao.carteira.endereco_controlador[2:])
    status = infra.status.endereco.lower()
    for tx, recibo in _transacoes(infra.cliente.w3):
        if (tx.get("to") or "").lower() != status:
            continue
        assert titular not in bytes(tx.get("input", tx.get("data", b"")))
        for log in recibo["logs"]:
            assert titular not in bytes(log["data"]) + b"".join(bytes(t) for t in log["topics"])
