"""Clientes dos contratos do Épico 2: ``IssuerRegistry`` e ``CredentialStatus``.

Nenhum dos dois recebe dado pessoal: o emissor é o endereço do seu DID e a
credencial é representada só pelo hash (32 bytes), calculado sobre os *digests*
com sal (ver :mod:`ssi_poc4.credentials.sd`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from eth_utils import to_checksum_address

from ssi_poc4.chain.client import Assinante, ClienteCadeia
from ssi_poc4.chain.did_registry import ZERO, RegistroDID, identidade_de


def _bytes32(hash_hex: str | bytes) -> bytes:
    if isinstance(hash_hex, bytes):
        dados = hash_hex
    else:
        dados = bytes.fromhex(hash_hex[2:] if hash_hex.startswith("0x") else hash_hex)
    if len(dados) != 32:
        raise ValueError("O hash da credencial deve ter 32 bytes.")
    return dados


class RegistroEmissores:
    """``IssuerRegistry``: emissores confiáveis, geridos pelo administrador."""

    def __init__(self, cliente: ClienteCadeia, contrato: Any) -> None:
        self.cliente = cliente
        self.contrato = contrato

    @property
    def endereco(self) -> str:
        return self.contrato.address

    @property
    def administrador(self) -> str:
        return to_checksum_address(self.contrato.functions.admin().call())

    def confiavel(self, emissor: str) -> bool:
        return bool(self.contrato.functions.isTrusted(identidade_de(emissor)).call())

    def incluir(self, emissor: str, admin: Assinante | None = None) -> None:
        self.cliente.enviar(
            self.contrato.functions.addIssuer(identidade_de(emissor)),
            admin or self.administrador,
            self.contrato.abi,
        )

    def remover(self, emissor: str, admin: Assinante | None = None) -> None:
        self.cliente.enviar(
            self.contrato.functions.removeIssuer(identidade_de(emissor)),
            admin or self.administrador,
            self.contrato.abi,
        )


@dataclass(frozen=True)
class EstadoCredencial:
    hash: str
    ancorada: bool
    emissor: str | None
    assinante: str | None
    ancorada_em: int
    valida_ate: int
    revogada: bool
    revogada_em: int


class StatusCredenciais:
    """``CredentialStatus``: âncora e revogação pelo hash da credencial."""

    def __init__(self, cliente: ClienteCadeia, contrato: Any) -> None:
        self.cliente = cliente
        self.contrato = contrato

    @property
    def endereco(self) -> str:
        return self.contrato.address

    def ancorar(self, emissor: str, hash_credencial: str, valida_ate: int, chave: Assinante):
        """Ancora o hash. ``chave`` deve controlar hoje o DID ``emissor``."""
        return self.cliente.enviar(
            self.contrato.functions.anchor(
                identidade_de(emissor), _bytes32(hash_credencial), int(valida_ate)
            ),
            chave,
            self.contrato.abi,
        )

    def revogar(self, hash_credencial: str, chave: Assinante) -> None:
        self.cliente.enviar(
            self.contrato.functions.revoke(_bytes32(hash_credencial)), chave, self.contrato.abi
        )

    def estado(self, hash_credencial: str) -> EstadoCredencial:
        r = self.contrato.functions.statusOf(_bytes32(hash_credencial)).call()
        ancorada = r[0] != ZERO
        return EstadoCredencial(
            hash=hash_credencial,
            ancorada=ancorada,
            emissor=to_checksum_address(r[0]) if ancorada else None,
            assinante=to_checksum_address(r[1]) if ancorada else None,
            ancorada_em=int(r[2]),
            valida_ate=int(r[3]),
            revogada=bool(r[4]),
            revogada_em=int(r[5]),
        )


@dataclass(frozen=True)
class Infraestrutura:
    """Os contratos da PoC, já ligados entre si (Épicos 1 a 3)."""

    registro_did: RegistroDID
    emissores: RegistroEmissores
    status: StatusCredenciais
    consentimentos: Any = None  # RegistroConsentimentos (Épico 3)
    auditoria: Any = None  # LogAuditoria (Épico 3)

    @property
    def cliente(self) -> ClienteCadeia:
        return self.registro_did.cliente
