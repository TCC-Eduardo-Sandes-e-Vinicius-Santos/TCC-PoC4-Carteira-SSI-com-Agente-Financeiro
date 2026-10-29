"""Clientes dos contratos do Épico 3: ``ConsentRegistry`` (EIP-712) e ``AuditLog``.

A carteira assina, com a chave que controla o DID do titular, mensagens tipadas
EIP-712 (``Consent`` e ``Revocation``); qualquer conta pode enviar a transação
(*relayer*). Na PoC o verificador envia o registro do consentimento e uma conta
de desenvolvimento do nó envia as revogações, para o endereço do titular nunca
ser o remetente (``docs/arquitetura.md``, Correlação por remetente).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from eth_account import Account
from eth_account.messages import encode_typed_data
from eth_utils import to_checksum_address

from ssi_poc4.chain.client import Assinante, ClienteCadeia
from ssi_poc4.chain.did_registry import ZERO, identidade_de
from ssi_poc4.identity.keys import ParDeChaves

NOME_DOMINIO = "PoC4ConsentRegistry"
VERSAO_DOMINIO = "1"


def _bytes32(hash_hex: str | bytes) -> bytes:
    dados = hash_hex if isinstance(hash_hex, bytes) else bytes.fromhex(hash_hex.removeprefix("0x"))
    if len(dados) != 32:
        raise ValueError("O hash deve ter 32 bytes.")
    return dados


def _dominio(chain_id: int, contrato: str) -> dict[str, Any]:
    return {
        "name": NOME_DOMINIO,
        "version": VERSAO_DOMINIO,
        "chainId": int(chain_id),
        "verifyingContract": to_checksum_address(contrato),
    }


_TIPO_DOMINIO = [
    {"name": "name", "type": "string"},
    {"name": "version", "type": "string"},
    {"name": "chainId", "type": "uint256"},
    {"name": "verifyingContract", "type": "address"},
]


def assinar_consentimento(
    chave: ParDeChaves,
    *,
    chain_id: int,
    contrato: str,
    titular: str,
    verificador: str,
    hash_recibo: str,
    valido_ate: int,
) -> str:
    """Autorização EIP-712 ``Consent`` assinada pela chave do titular."""
    mensagem = {
        "types": {
            "EIP712Domain": _TIPO_DOMINIO,
            "Consent": [
                {"name": "holder", "type": "address"},
                {"name": "verifier", "type": "address"},
                {"name": "receiptHash", "type": "bytes32"},
                {"name": "validUntil", "type": "uint64"},
            ],
        },
        "primaryType": "Consent",
        "domain": _dominio(chain_id, contrato),
        "message": {
            "holder": identidade_de(titular),
            "verifier": identidade_de(verificador),
            "receiptHash": _bytes32(hash_recibo),
            "validUntil": int(valido_ate),
        },
    }
    assinada = Account.sign_message(encode_typed_data(full_message=mensagem), chave.chave_privada)
    return "0x" + bytes(assinada.signature).hex()


def assinar_revogacao(chave: ParDeChaves, *, chain_id: int, contrato: str, hash_recibo: str) -> str:
    """Autorização EIP-712 ``Revocation`` assinada pela chave do titular."""
    mensagem = {
        "types": {
            "EIP712Domain": _TIPO_DOMINIO,
            "Revocation": [{"name": "receiptHash", "type": "bytes32"}],
        },
        "primaryType": "Revocation",
        "domain": _dominio(chain_id, contrato),
        "message": {"receiptHash": _bytes32(hash_recibo)},
    }
    assinada = Account.sign_message(encode_typed_data(full_message=mensagem), chave.chave_privada)
    return "0x" + bytes(assinada.signature).hex()


@dataclass(frozen=True)
class EstadoConsentimento:
    hash: str
    registrado: bool
    titular: str | None
    verificador: str | None
    valido_ate: int
    registrado_em: int
    revogado: bool
    revogado_em: int


class RegistroConsentimentos:
    """``ConsentRegistry``: hash do recibo, validade e revogação."""

    def __init__(self, cliente: ClienteCadeia, contrato: Any) -> None:
        self.cliente = cliente
        self.contrato = contrato

    @property
    def endereco(self) -> str:
        return self.contrato.address

    def _relayer(self, relayer: Assinante | None) -> Assinante:
        return relayer or self.cliente.conta_de_teste(0)

    def registrar(
        self,
        titular: str,
        verificador: str,
        hash_recibo: str,
        valido_ate: int,
        assinatura: str,
        relayer: Assinante | None = None,
    ) -> None:
        self.cliente.enviar(
            self.contrato.functions.register(
                identidade_de(titular),
                identidade_de(verificador),
                _bytes32(hash_recibo),
                int(valido_ate),
                bytes.fromhex(assinatura.removeprefix("0x")),
            ),
            self._relayer(relayer),
            self.contrato.abi,
        )

    def revogar(self, hash_recibo: str, assinatura: str, relayer: Assinante | None = None) -> None:
        self.cliente.enviar(
            self.contrato.functions.revoke(
                _bytes32(hash_recibo), bytes.fromhex(assinatura.removeprefix("0x"))
            ),
            self._relayer(relayer),
            self.contrato.abi,
        )

    def vigente(self, hash_recibo: str, verificador: str) -> bool:
        return bool(
            self.contrato.functions.isValid(
                _bytes32(hash_recibo), identidade_de(verificador)
            ).call()
        )

    def estado(self, hash_recibo: str) -> EstadoConsentimento:
        r = self.contrato.functions.statusOf(_bytes32(hash_recibo)).call()
        registrado = r[0] != ZERO
        return EstadoConsentimento(
            hash=hash_recibo,
            registrado=registrado,
            titular=to_checksum_address(r[0]) if registrado else None,
            verificador=to_checksum_address(r[1]) if registrado else None,
            valido_ate=int(r[2]),
            registrado_em=int(r[3]),
            revogado=bool(r[4]),
            revogado_em=int(r[5]),
        )


class LogAuditoria:
    """``AuditLog``: hashes de eventos de acesso."""

    def __init__(self, cliente: ClienteCadeia, contrato: Any) -> None:
        self.cliente = cliente
        self.contrato = contrato

    @property
    def endereco(self) -> str:
        return self.contrato.address

    @property
    def total(self) -> int:
        return int(self.contrato.functions.count().call())

    def registrar(self, hash_evento: str, remetente: Assinante) -> None:
        self.cliente.enviar(
            self.contrato.functions.record(_bytes32(hash_evento)), remetente, self.contrato.abi
        )

    def registro(self, hash_evento: str) -> tuple[str, int] | None:
        """``(quem registrou, quando)`` ou ``None`` se o hash não está na trilha."""
        quem, quando = self.contrato.functions.recordOf(_bytes32(hash_evento)).call()
        return None if int(quando) == 0 else (to_checksum_address(quem), int(quando))

    def eventos(self) -> list[dict[str, Any]]:
        """Todos os registros (hash, remetente, data): a visão do auditor, sem dados."""
        return [
            {
                "hash": "0x" + bytes(log["args"]["eventHash"]).hex(),
                "remetente": to_checksum_address(log["args"]["recorder"]),
                "registrado_em": int(log["args"]["recordedAt"]),
            }
            for log in self.contrato.events.AccessRecorded().get_logs(from_block=0)
        ]
