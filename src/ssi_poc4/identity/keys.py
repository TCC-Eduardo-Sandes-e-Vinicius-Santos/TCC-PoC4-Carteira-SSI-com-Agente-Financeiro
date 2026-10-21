"""Par de chaves secp256k1 gerado localmente (US01, *Aplicar ECC*).

A chave privada nasce no dispositivo do titular a partir do gerador criptográfico
do sistema operacional (``secrets``) e nunca sai da carteira em claro. O endereço
Ethereum é derivado da chave pública como no Ethereum: os 20 últimos bytes do
``keccak256`` da chave pública não comprimida (64 bytes, sem o prefixo ``0x04``).
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field

from eth_account import Account
from eth_account.messages import encode_defunct
from eth_keys import keys as eth_keys
from eth_utils import keccak, to_checksum_address

# Ordem do grupo da curva secp256k1: a chave privada deve estar em [1, n - 1].
SECP256K1_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


class ChaveInvalida(ValueError):
    """Chave privada fora do intervalo da curva ou mal formada."""


@dataclass(frozen=True)
class ParDeChaves:
    """Par de chaves secp256k1. A chave privada não aparece em ``repr``/logs."""

    chave_privada: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if len(self.chave_privada) != 32:
            raise ChaveInvalida("A chave privada secp256k1 deve ter 32 bytes.")
        if not 1 <= int.from_bytes(self.chave_privada, "big") < SECP256K1_N:
            raise ChaveInvalida("Chave privada fora do intervalo da curva secp256k1.")

    @property
    def chave_publica(self) -> bytes:
        """Chave pública não comprimida (64 bytes: X || Y)."""
        return eth_keys.PrivateKey(self.chave_privada).public_key.to_bytes()

    @property
    def endereco(self) -> str:
        """Endereço Ethereum (checksum EIP-55) correspondente à chave pública."""
        return endereco_da_chave_publica(self.chave_publica)

    @property
    def chave_privada_hex(self) -> str:
        return "0x" + self.chave_privada.hex()

    def conta(self):
        """``LocalAccount`` do eth-account, para assinar transações e mensagens."""
        return Account.from_key(self.chave_privada)

    def assinar(self, mensagem: bytes) -> str:
        """Assinatura EIP-191 (``personal_sign``) da mensagem, em hex."""
        assinada = Account.sign_message(encode_defunct(primitive=mensagem), self.chave_privada)
        return "0x" + bytes(assinada.signature).hex()


def gerar_par_de_chaves() -> ParDeChaves:
    """Gera um par de chaves secp256k1 localmente, sem rede e sem terceiros."""
    while True:
        candidata = secrets.token_bytes(32)
        if 1 <= int.from_bytes(candidata, "big") < SECP256K1_N:
            return ParDeChaves(candidata)


def par_de_chave_privada(chave_hex: str | bytes) -> ParDeChaves:
    """Reconstrói o par a partir da chave privada (hex com ou sem ``0x``, ou bytes)."""
    if isinstance(chave_hex, bytes):
        return ParDeChaves(chave_hex)
    texto = chave_hex[2:] if chave_hex.startswith(("0x", "0X")) else chave_hex
    try:
        return ParDeChaves(bytes.fromhex(texto))
    except ValueError as exc:
        raise ChaveInvalida("Chave privada em hexadecimal inválida.") from exc


def endereco_da_chave_publica(chave_publica: bytes) -> str:
    """``keccak256(pub)[-20:]`` com checksum EIP-55."""
    if len(chave_publica) == 65 and chave_publica[0] == 4:
        chave_publica = chave_publica[1:]
    if len(chave_publica) != 64:
        raise ChaveInvalida("Chave pública não comprimida deve ter 64 bytes.")
    return to_checksum_address(keccak(chave_publica)[-20:])


def verificar_assinatura(mensagem: bytes, assinatura: str, endereco: str) -> bool:
    """Confere se ``assinatura`` (EIP-191) sobre ``mensagem`` foi feita por ``endereco``."""
    try:
        recuperado = Account.recover_message(
            encode_defunct(primitive=mensagem), signature=assinatura
        )
    except Exception:  # assinatura mal formada
        return False
    return recuperado.lower() == endereco.lower()
