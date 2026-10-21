"""Senha + TOTP para abrir a carteira (*Autenticar por Multifator*).

Limite declarado (``docs/arquitetura.md``): o TOTP é um **controle de
interface**. O segredo fica dentro do arquivo cifrado e é conferido depois de
decifrar com a senha; ele não entra na derivação da chave. Contra a cópia do
arquivo, a proteção é a senha forte com scrypt (``wallet_store``).

A política de senha é aplicada na criação da carteira e na exportação.
"""

from __future__ import annotations

import string

import pyotp

EMISSOR_TOTP = "PoC4 Carteira SSI"
TAMANHO_MINIMO_SENHA = 12
# Senhas óbvias, recusadas mesmo que atinjam o tamanho mínimo
_PROIBIDAS = {"senha123456789", "123456789012", "qwertyuiop12", "password1234", "carteira1234"}


class SenhaFraca(ValueError):
    """Senha fora da política mínima."""


def validar_senha(senha: str) -> None:
    """Política mínima: 12+ caracteres e 3 das 4 classes (minúscula, maiúscula,
    dígito, símbolo). Levanta :class:`SenhaFraca` com os motivos."""
    motivos = []
    if len(senha) < TAMANHO_MINIMO_SENHA:
        motivos.append(f"ter pelo menos {TAMANHO_MINIMO_SENHA} caracteres")
    classes = sum(
        [
            any(c.islower() for c in senha),
            any(c.isupper() for c in senha),
            any(c.isdigit() for c in senha),
            any(c in string.punctuation or c.isspace() for c in senha),
        ]
    )
    if classes < 3:
        motivos.append("combinar ao menos 3 entre minúsculas, maiúsculas, dígitos e símbolos")
    if senha.lower() in _PROIBIDAS or len(set(senha)) < 5:
        motivos.append("não ser uma senha óbvia ou repetitiva")
    if motivos:
        raise SenhaFraca("A senha deve " + "; ".join(motivos) + ".")


def gerar_segredo_totp() -> str:
    """Segredo TOTP aleatório (base32, 160 bits)."""
    return pyotp.random_base32(length=32)


def uri_provisionamento(segredo: str, rotulo: str) -> str:
    """URI ``otpauth://`` para cadastrar no aplicativo autenticador."""
    return pyotp.TOTP(segredo).provisioning_uri(name=rotulo, issuer_name=EMISSOR_TOTP)


def codigo_atual(segredo: str) -> str:
    """Código vigente (usado em testes e no modo de demonstração da interface)."""
    return pyotp.TOTP(segredo).now()


def verificar_codigo(segredo: str, codigo: str, janela: int = 1) -> bool:
    """Confere o código de 6 dígitos, tolerando ``janela`` passos de 30 s de defasagem."""
    codigo = (codigo or "").strip().replace(" ", "")
    if not (codigo.isdigit() and len(codigo) == 6):
        return False
    return bool(pyotp.TOTP(segredo).verify(codigo, valid_window=janela))
