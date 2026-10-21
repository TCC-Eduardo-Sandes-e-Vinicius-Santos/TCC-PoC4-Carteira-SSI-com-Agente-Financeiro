"""Cliente Ethereum (web3.py) usado pela carteira, emissor e verificador.

Dois *backends*, escolhidos por ``SSI_CHAIN_BACKEND``:

- ``eth-tester``: cadeia em memória (py-evm), usada nos testes e no CI;
- ``rpc``: nó JSON-RPC em ``CHAIN_RPC_URL`` (Anvil no Docker Compose).

As transações do titular são assinadas **localmente** com a chave da carteira
(``send_raw_transaction``); o nó nunca recebe a chave privada. Em cadeias de
desenvolvimento, :meth:`ClienteCadeia.garantir_saldo` abastece o endereço do
titular a partir da conta de teste do nó, para pagar o gás.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from typing import Any

from eth_account import Account
from eth_account.signers.local import LocalAccount
from eth_utils import keccak, to_checksum_address
from web3 import Web3
from web3.exceptions import ContractCustomError, ContractLogicError, ContractPanicError

from ssi_poc4.identity.keys import ParDeChaves

BACKENDS = ("rpc", "eth-tester")
SALDO_MINIMO = Web3.to_wei(0.05, "ether")
ABASTECIMENTO = Web3.to_wei(1, "ether")

# Quem assina: par de chaves da carteira, conta do eth-account ou conta destravada no nó.
Assinante = ParDeChaves | LocalAccount | str


class ErroCadeia(RuntimeError):
    """Falha ao falar com a cadeia."""


class CadeiaIndisponivel(ErroCadeia):
    """Nó JSON-RPC fora do ar ou backend inválido."""


class TransacaoRevertida(ErroCadeia):
    """O contrato rejeitou a operação (``revert``). ``erro`` traz o nome do erro Solidity."""

    def __init__(self, erro: str, detalhe: str = "") -> None:
        self.erro = erro
        super().__init__(f"{erro}{': ' + detalhe if detalhe else ''}")


def conectar(backend: str | None = None, url: str | None = None) -> Web3:
    backend = backend or os.environ.get("SSI_CHAIN_BACKEND", "rpc")
    if backend == "eth-tester":
        from eth_tester import EthereumTester, PyEVMBackend
        from web3 import EthereumTesterProvider

        return Web3(EthereumTesterProvider(EthereumTester(PyEVMBackend())))
    if backend == "rpc":
        url = url or os.environ.get("CHAIN_RPC_URL", "http://localhost:8545")
        w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 10}))
        if not w3.is_connected():
            raise CadeiaIndisponivel(f"Nó Ethereum indisponível em {url}.")
        return w3
    raise CadeiaIndisponivel(
        f"SSI_CHAIN_BACKEND={backend!r} inválido (use {' | '.join(BACKENDS)})."
    )


def _seletores_de_erro(abi: Iterable[dict[str, Any]]) -> dict[str, str]:
    seletores = {}
    for item in abi:
        if item.get("type") == "error":
            assinatura = f"{item['name']}({','.join(i['type'] for i in item.get('inputs', []))})"
            seletores["0x" + keccak(text=assinatura)[:4].hex()] = item["name"]
    return seletores


def _dados_de_revert(exc: BaseException) -> bytes | None:
    """Bytes de retorno do revert numa exceção do eth-tester (``TransactionFailed``)."""
    if type(exc).__name__ != "TransactionFailed":
        return None
    atual: BaseException | None = exc
    while atual is not None:
        arg = atual.args[0] if atual.args else None
        if isinstance(arg, Exception) and arg.args:
            arg = arg.args[0]
        if isinstance(arg, bytes):
            return arg
        atual = atual.__cause__ or atual.__context__
    return b""


class ClienteCadeia:
    """Envelope fino sobre ``Web3`` com envio assinado, erros legíveis e relógio."""

    def __init__(self, w3: Web3) -> None:
        self.w3 = w3

    @classmethod
    def do_ambiente(cls) -> ClienteCadeia:
        return cls(conectar())

    @property
    def chain_id(self) -> int:
        return int(self.w3.eth.chain_id)

    @property
    def eh_eth_tester(self) -> bool:
        return hasattr(self.w3.provider, "ethereum_tester")

    # -- contas ------------------------------------------------------------
    def conta_de_teste(self, indice: int = 0) -> str:
        """Conta destravada do nó de desenvolvimento (eth-tester ou Anvil)."""
        contas = self.w3.eth.accounts
        if len(contas) <= indice:
            raise ErroCadeia("O nó não expõe contas de desenvolvimento destravadas.")
        return to_checksum_address(contas[indice])

    def saldo(self, endereco: str) -> int:
        return int(self.w3.eth.get_balance(to_checksum_address(endereco)))

    def garantir_saldo(self, endereco: str, minimo: int = SALDO_MINIMO) -> None:
        """Abastece ``endereco`` com 1 ETH de teste se o saldo for menor que ``minimo``."""
        endereco = to_checksum_address(endereco)
        if self.saldo(endereco) >= minimo:
            return
        origem = self.conta_de_teste(0)
        tx = self.w3.eth.send_transaction({"from": origem, "to": endereco, "value": ABASTECIMENTO})
        self.w3.eth.wait_for_transaction_receipt(tx)

    # -- transações --------------------------------------------------------
    def enviar(self, chamada: Any, assinante: Assinante, abi: list[dict[str, Any]] | None = None):
        """Envia a chamada de contrato assinada por ``assinante`` e devolve o recibo.

        Reverts viram :class:`TransacaoRevertida` com o nome do erro do contrato.
        """
        abi = abi if abi is not None else getattr(chamada, "contract_abi", None) or []
        try:
            if isinstance(assinante, str):
                tx_hash = chamada.transact({"from": to_checksum_address(assinante)})
            else:
                conta = assinante.conta() if isinstance(assinante, ParDeChaves) else assinante
                self.garantir_saldo(conta.address)
                tx = chamada.build_transaction(
                    {
                        "from": conta.address,
                        "nonce": self.w3.eth.get_transaction_count(conta.address, "pending"),
                        "chainId": self.chain_id,
                    }
                )
                assinada = Account.sign_transaction(tx, conta.key)
                tx_hash = self.w3.eth.send_raw_transaction(assinada.raw_transaction)
        except ContractCustomError as exc:
            raise self._traduzir(exc, abi) from exc
        except (ContractLogicError, ContractPanicError) as exc:
            raise TransacaoRevertida("Revert", str(exc)) from exc
        except Exception as exc:
            # eth-tester: o revert chega como TransactionFailed, com os bytes do erro
            # no contexto da exceção original.
            dados = _dados_de_revert(exc)
            if dados is None:
                raise
            raise self._traduzir(ContractCustomError(data="0x" + dados.hex()), abi) from exc
        recibo = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        if recibo["status"] != 1:
            raise TransacaoRevertida("Revert", f"transação {tx_hash.hex()} falhou")
        return recibo

    @staticmethod
    def _traduzir(exc: ContractCustomError, abi: list[dict[str, Any]]) -> TransacaoRevertida:
        dados = exc.data if isinstance(exc.data, str) else str(exc.message or "")
        dados = dados if dados.startswith("0x") else "0x" + dados
        nome = _seletores_de_erro(abi).get(dados[:10].lower(), "Revert")
        return TransacaoRevertida(nome, dados if nome == "Revert" else "")

    # -- relógio -----------------------------------------------------------
    def timestamp(self) -> int:
        return int(self.w3.eth.get_block("latest")["timestamp"])

    def avancar_tempo(self, segundos: int) -> int:
        """Avança o relógio da cadeia de desenvolvimento e minera um bloco.

        Só para simulação (testes e demonstração dos atrasos do ``DIDRegistry``):
        eth-tester usa ``time_travel``; Anvil/Hardhat, ``evm_increaseTime``.
        """
        if self.eh_eth_tester:
            tester = self.w3.provider.ethereum_tester
            tester.time_travel(self.timestamp() + int(segundos))
            tester.mine_blocks(1)  # o "latest" passa a refletir o novo horário
        else:
            resposta = self.w3.provider.make_request("evm_increaseTime", [int(segundos)])
            if "error" in resposta:
                raise ErroCadeia(
                    "O nó não permite avançar o tempo (não é cadeia de desenvolvimento)."
                )
            self.w3.provider.make_request("evm_mine", [])
        return self.timestamp()
