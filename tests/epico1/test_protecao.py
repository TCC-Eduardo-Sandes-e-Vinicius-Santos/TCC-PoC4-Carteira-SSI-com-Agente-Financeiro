"""Proteção (US17, parte do Épico 1): o DIDRegistry nunca recebe dado pessoal.

Todo dado que chega à cadeia entra pela entrada (``input``) de uma transação e
todo registro público sai em eventos (``logs``). Depois de um ciclo completo da
identidade (guardiões, rotação, recuperação e desativação), o teste varre as
entradas e os logs de todos os blocos e confirma que nenhum atributo, nome de
atributo, chave privada ou segredo TOTP aparece, em texto ou em hexadecimal.
"""

from __future__ import annotations

from ssi_poc4.identity import recovery
from ssi_poc4.privacy.deletion import excluir_identidade

ATRIBUTOS = {
    "nome_completo": "Ana Sintética Souza",
    "cpf": "390.533.447-05",
    "data_nascimento": "1990-05-17",
}


def _bytes_da_cadeia(w3) -> bytes:
    blob = bytearray()
    for numero in range(w3.eth.block_number + 1):
        bloco = w3.eth.get_block(numero, full_transactions=True)
        for tx in bloco["transactions"]:
            blob += bytes(tx.get("input", tx.get("data", b"")))
            recibo = w3.eth.get_transaction_receipt(tx["hash"])
            for log in recibo["logs"]:
                blob += bytes(log["data"])
                for topico in log["topics"]:
                    blob += bytes(topico)
    return bytes(blob)


def test_ciclo_completo_sem_dado_pessoal_na_cadeia(
    registro, sessao, guardioes, ativar_guardioes, senha, totp, tmp_path
):
    c = sessao.carteira
    for nome, valor in ATRIBUTOS.items():
        c.definir_atributo(nome, valor)
    sessao.salvar()
    segredos = [*ATRIBUTOS.values(), *ATRIBUTOS.keys(), c.segredo_totp]
    chaves_privadas = [c.chave_privada]

    ativar_guardioes(sessao, guardioes)
    recovery.agendar_rotacao(sessao, registro)
    registro.cliente.avancar_tempo(registro.owner_delay + 1)
    recovery.concluir_rotacao(sessao, registro)
    chaves_privadas.append(c.chave_privada)

    op = registro.votar_recuperacao(c.did, recovery.preparar_recuperacao().endereco, guardioes[0])
    assert op is None
    excluir_identidade(
        senha, totp(sessao), registro, caminho=sessao.caminho, pasta_comprovantes=tmp_path / "comp"
    )

    blob = _bytes_da_cadeia(registro.cliente.w3)
    assert blob, "a varredura deve ter encontrado transações"
    for segredo in segredos:
        assert segredo.encode() not in blob
        assert segredo.encode().hex().encode() not in blob  # nem como texto hex
    for chave in chaves_privadas:
        assert bytes.fromhex(chave[2:]) not in blob
