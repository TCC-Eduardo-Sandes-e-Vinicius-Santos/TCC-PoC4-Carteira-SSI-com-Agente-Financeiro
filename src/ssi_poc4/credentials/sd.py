"""Divulgação seletiva na regra do SD-JWT (RFC 9901) e hash canônico da credencial.

- *Disclosure*: array JSON ``[sal, nome, valor]`` em UTF-8, codificado em base64url
  sem preenchimento; o sal tem 16 bytes aleatórios (128 bits), também em base64url.
- *Digest*: ``base64url(sha256(disclosure))``, calculado sobre a string ASCII da
  disclosure (RFC 9901, seção 4.2.3). A credencial só contém os digests (``_sd``).
- Hash da credencial: ``sha256`` da credencial sem ``proof``, serializada de forma
  canônica (chaves ordenadas, sem espaços, UTF-8, como no JCS/RFC 8785 para os tipos
  usados aqui: textos, inteiros, booleanos, listas e objetos; números de ponto
  flutuante são recusados para não depender da serialização de floats).
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any

ALGORITMO = "sha-256"
TAMANHO_SAL = 16
NOMES_RESERVADOS = {"_sd", "...", "_sd_alg"}


class DisclosureInvalida(ValueError):
    """Disclosure mal formada (não é base64url de um array ``[sal, nome, valor]``)."""


def b64url(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


def de_b64url(texto: str) -> bytes:
    if not isinstance(texto, str) or not texto or "=" in texto:
        raise DisclosureInvalida("base64url inválido.")
    try:
        return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))
    except (ValueError, TypeError) as exc:
        raise DisclosureInvalida("base64url inválido.") from exc


def gerar_sal() -> str:
    return b64url(secrets.token_bytes(TAMANHO_SAL))


def criar_disclosure(nome: str, valor: Any, sal: str | None = None) -> str:
    """``base64url(UTF-8(JSON([sal, nome, valor])))``."""
    if not isinstance(nome, str) or not nome or nome in NOMES_RESERVADOS:
        raise DisclosureInvalida(f"Nome de atributo inválido: {nome!r}")
    _sem_float(valor)
    array = json.dumps([sal or gerar_sal(), nome, valor], ensure_ascii=False)
    return b64url(array.encode("utf-8"))


def ler_disclosure(disclosure: str) -> tuple[str, str, Any]:
    """Devolve ``(sal, nome, valor)``; valida a estrutura."""
    try:
        conteudo = json.loads(de_b64url(disclosure).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DisclosureInvalida("conteúdo não é JSON UTF-8.") from exc
    if not (isinstance(conteudo, list) and len(conteudo) == 3):
        raise DisclosureInvalida("a disclosure deve ser um array [sal, nome, valor].")
    sal, nome, valor = conteudo
    if not isinstance(sal, str) or not isinstance(nome, str) or nome in NOMES_RESERVADOS:
        raise DisclosureInvalida("sal e nome devem ser textos; nome não pode ser reservado.")
    return sal, nome, valor


def digest(disclosure: str) -> str:
    """``base64url(sha256(ASCII(disclosure)))``."""
    return b64url(hashlib.sha256(disclosure.encode("ascii")).digest())


def _sem_float(valor: Any) -> None:
    if isinstance(valor, float):
        raise ValueError("Valores de ponto flutuante não são aceitos na credencial.")
    if isinstance(valor, dict):
        for v in valor.values():
            _sem_float(v)
    elif isinstance(valor, (list, tuple)):
        for v in valor:
            _sem_float(v)


def canonico(objeto: Any) -> bytes:
    """Serialização canônica (subconjunto do JCS, RFC 8785) em UTF-8."""
    _sem_float(objeto)
    return json.dumps(objeto, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def hash_credencial(credencial: dict[str, Any]) -> str:
    """``0x`` + sha256 da credencial canônica, sem ``proof``. É o valor ancorado."""
    sem_prova = {k: v for k, v in credencial.items() if k != "proof"}
    return "0x" + hashlib.sha256(canonico(sem_prova)).hexdigest()


def hash_apresentacao(hash_cred: str, disclosures: list[str]) -> str:
    """Vincula a assinatura do titular à credencial e às disclosures reveladas."""
    return b64url(
        hashlib.sha256(canonico({"credencial": hash_cred, "disclosures": disclosures})).digest()
    )
