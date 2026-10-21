"""DID ``did:ethr`` derivado localmente da chave pública (US01, *Gerar DID Local*).

Como no ERC-1056, o DID existe sem nenhuma transação: ``did:ethr:0x<endereço>``,
e o dono padrão é o próprio endereço. A cadeia só é acionada para rotação de
chave, guardiões ou desativação (``DIDRegistry``).

O documento DID é montado a partir do estado do ``DIDRegistry`` (dono atual,
versão, desativação), por isso a resolução depende só da cadeia e não do emissor
(US05). A sintaxe segue o método ``did:ethr``; o registro e a resolução são
próprios da PoC (ver ``docs/arquitetura.md``, Interoperabilidade).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from eth_utils import is_hex_address, to_checksum_address

from ssi_poc4.identity.keys import ParDeChaves

METODO = "ethr"
PREFIXO = f"did:{METODO}:"
# did:ethr:0x<40 hex>  ou  did:ethr:<rede>:0x<40 hex>  (rede: nome ou 0x<chainId>)
_RE_DID = re.compile(
    r"^did:ethr:(?:(?P<rede>[a-zA-Z0-9_-]+|0x[0-9a-fA-F]+):)?(?P<end>0x[0-9a-fA-F]{40})$"
)

CONTEXTOS = [
    "https://www.w3.org/ns/did/v1",
    "https://w3id.org/security/suites/secp256k1recovery-2020/v2",
]


class DIDInvalido(ValueError):
    """Texto que não segue a sintaxe ``did:ethr``."""


@dataclass(frozen=True)
class DIDEthr:
    endereco: str
    rede: str | None = None

    def __str__(self) -> str:
        meio = f"{self.rede}:" if self.rede else ""
        return f"{PREFIXO}{meio}{self.endereco}"


def did_de_endereco(endereco: str, rede: str | None = None) -> str:
    """``did:ethr:0x<Endereço>`` (checksum EIP-55)."""
    if not is_hex_address(endereco):
        raise DIDInvalido(f"Endereço Ethereum inválido: {endereco!r}")
    return str(DIDEthr(to_checksum_address(endereco), rede))


def did_de_chaves(par: ParDeChaves, rede: str | None = None) -> str:
    """Deriva o DID do par de chaves, localmente e sem transação."""
    return did_de_endereco(par.endereco, rede)


def analisar(did: str) -> DIDEthr:
    m = _RE_DID.match(did or "")
    if not m:
        raise DIDInvalido(f"DID fora da sintaxe did:ethr: {did!r}")
    return DIDEthr(to_checksum_address(m["end"]), m["rede"])


def endereco_do_did(did: str) -> str:
    """Endereço (identidade) contido no DID."""
    return analisar(did).endereco


def documento_did(
    did: str,
    dono: str | None,
    chain_id: int,
    *,
    desativado: bool = False,
    versao: int = 0,
    guardioes: list[str] | None = None,
    limiar: int = 0,
    registro: str | None = None,
) -> dict[str, Any]:
    """Resultado de resolução: documento DID (W3C DID Core) + metadados.

    O método de verificação é o dono atual (``EcdsaSecp256k1RecoveryMethod2020``
    com ``blockchainAccountId`` CAIP-10). Um DID desativado não tem métodos.
    """
    did = str(analisar(did))
    metadados: dict[str, Any] = {
        "deactivated": desativado,
        "versionId": str(versao),
        "guardians": list(guardioes or []),
        "threshold": limiar,
    }
    if registro:
        metadados["registry"] = f"eip155:{chain_id}:{registro}"
    documento: dict[str, Any] = {"@context": CONTEXTOS, "id": did}
    if not desativado and dono:
        vm_id = f"{did}#controller"
        documento["verificationMethod"] = [
            {
                "id": vm_id,
                "type": "EcdsaSecp256k1RecoveryMethod2020",
                "controller": did,
                "blockchainAccountId": f"eip155:{chain_id}:{to_checksum_address(dono)}",
            }
        ]
        documento["authentication"] = [vm_id]
        documento["assertionMethod"] = [vm_id]
    return {
        "didDocument": documento,
        "didDocumentMetadata": metadados,
        "didResolutionMetadata": {"contentType": "application/did+json"},
    }
