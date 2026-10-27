"""Esquema da credencial KYC e validações do emissor (US06, US21, US22).

Atributos (``docs/arquitetura.md``): ``nome_completo``, ``cpf``,
``data_nascimento``, ``maior_de_18`` (predicado), ``renda_faixa`` (faixa, nunca a
renda exata), ``restricao_cadastral`` e ``score_faixa``.

O emissor **calcula** ``maior_de_18`` a partir da data de nascimento e recusa a
emissão a menores (US22). A renda exata, se informada, vira faixa e é descartada.
Toda entrada passa pelas mesmas validações na emissão e na retificação (US21):
CPF com dígito verificador, domínio dos enums e coerência entre data e predicado.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

ATRIBUTOS = (
    "nome_completo",
    "cpf",
    "data_nascimento",
    "maior_de_18",
    "renda_faixa",
    "restricao_cadastral",
    "score_faixa",
)
RENDA_FAIXAS = ("ate_3k", "3k_5k", "5k_10k", "10k_mais")
SCORE_FAIXAS = ("baixo", "medio", "alto")
IDADE_MINIMA = 18

ROTULOS = {
    "nome_completo": "Nome completo",
    "cpf": "CPF",
    "data_nascimento": "Data de nascimento",
    "maior_de_18": "Maior de 18 anos",
    "renda_faixa": "Faixa de renda",
    "restricao_cadastral": "Restrição cadastral",
    "score_faixa": "Faixa de score",
}


class ErroValidacao(ValueError):
    """Valor inválido para um atributo; ``campo`` indica qual."""

    def __init__(self, campo: str, mensagem: str) -> None:
        self.campo = campo
        super().__init__(f"{ROTULOS.get(campo, campo)}: {mensagem}")


class EmissaoRecusada(ErroValidacao):
    """O emissor não emite a credencial (ex.: titular menor de 18 anos, US22)."""


# --------------------------------------------------------------------------- #
# Validadores
# --------------------------------------------------------------------------- #
def validar_cpf(cpf: str) -> str:
    """CPF com dígitos verificadores; devolve no formato ``000.000.000-00``."""
    digitos = re.sub(r"\D", "", str(cpf or ""))
    if len(digitos) != 11:
        raise ErroValidacao("cpf", "deve ter 11 dígitos.")
    if digitos == digitos[0] * 11:
        raise ErroValidacao("cpf", "sequência repetida não é um CPF válido.")
    for posicao in (9, 10):
        soma = sum(int(digitos[i]) * (posicao + 1 - i) for i in range(posicao))
        dv = (soma * 10) % 11 % 10
        if dv != int(digitos[posicao]):
            raise ErroValidacao("cpf", "dígito verificador inválido.")
    return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"


def validar_nome(nome: str) -> str:
    nome = " ".join(str(nome or "").split())
    if not 3 <= len(nome) <= 120:
        raise ErroValidacao("nome_completo", "deve ter entre 3 e 120 caracteres.")
    if not all(c.isalpha() or c in " '-." for c in nome):
        raise ErroValidacao(
            "nome_completo", "use apenas letras, espaços, apóstrofo, hífen e ponto."
        )
    return nome


def validar_data(texto: str | date) -> date:
    if isinstance(texto, date):
        return texto
    try:
        return date.fromisoformat(str(texto).strip())
    except ValueError as exc:
        raise ErroValidacao("data_nascimento", "use o formato AAAA-MM-DD.") from exc


def idade_em(nascimento: date, referencia: date) -> int:
    return (
        referencia.year
        - nascimento.year
        - ((referencia.month, referencia.day) < (nascimento.month, nascimento.day))
    )


def faixa_de_renda(renda_mensal: float | int) -> str:
    """Renda mensal (R$) -> faixa. A renda exata não entra na credencial."""
    try:
        renda = float(renda_mensal)
    except (TypeError, ValueError) as exc:
        raise ErroValidacao("renda_faixa", "renda mensal deve ser um número.") from exc
    if renda < 0:
        raise ErroValidacao("renda_faixa", "renda mensal não pode ser negativa.")
    if renda <= 3000:
        return "ate_3k"
    if renda <= 5000:
        return "3k_5k"
    if renda <= 10000:
        return "5k_10k"
    return "10k_mais"


def _booleano(campo: str, valor: Any) -> bool:
    if isinstance(valor, bool):
        return valor
    texto = str(valor).strip().lower()
    if texto in {"true", "sim", "s", "1"}:
        return True
    if texto in {"false", "nao", "não", "n", "0"}:
        return False
    raise ErroValidacao(campo, "deve ser verdadeiro ou falso (sim/não).")


def _enum(campo: str, valor: Any, dominio: tuple[str, ...]) -> str:
    if valor not in dominio:
        raise ErroValidacao(campo, f"valor {valor!r} fora do domínio {', '.join(dominio)}.")
    return str(valor)


def montar_claims(dados: Mapping[str, Any], referencia: date) -> dict[str, Any]:
    """Valida e normaliza os dados do titular e devolve os 7 atributos da credencial.

    - ``maior_de_18`` é calculado; se vier informado e não bater com a data, é erro.
    - ``renda_mensal`` (opcional) vira ``renda_faixa``; se as duas vierem, devem bater.
    - Menor de 18 anos: :class:`EmissaoRecusada`.
    """
    conhecidos = set(ATRIBUTOS) | {"renda_mensal"}
    extras = set(dados) - conhecidos
    if extras:
        raise ErroValidacao(sorted(extras)[0], "atributo fora do esquema da credencial KYC.")

    nascimento = validar_data(dados.get("data_nascimento", ""))
    if nascimento > referencia:
        raise ErroValidacao("data_nascimento", "não pode estar no futuro.")
    maior = idade_em(nascimento, referencia) >= IDADE_MINIMA
    if "maior_de_18" in dados and _booleano("maior_de_18", dados["maior_de_18"]) != maior:
        raise ErroValidacao(
            "maior_de_18", "incoerente com a data de nascimento (o valor é calculado pelo emissor)."
        )
    if not maior:
        raise EmissaoRecusada(
            "maior_de_18",
            f"emissão recusada: a credencial KYC só é emitida a maiores de {IDADE_MINIMA} anos.",
        )

    if "renda_mensal" in dados and dados["renda_mensal"] not in (None, ""):
        faixa = faixa_de_renda(dados["renda_mensal"])
        if dados.get("renda_faixa") not in (None, "", faixa):
            raise ErroValidacao("renda_faixa", "incoerente com a renda mensal informada.")
    else:
        faixa = _enum("renda_faixa", dados.get("renda_faixa"), RENDA_FAIXAS)

    return {
        "nome_completo": validar_nome(dados.get("nome_completo", "")),
        "cpf": validar_cpf(dados.get("cpf", "")),
        "data_nascimento": nascimento.isoformat(),
        "maior_de_18": True,
        "renda_faixa": faixa,
        "restricao_cadastral": _booleano(
            "restricao_cadastral", dados.get("restricao_cadastral", "")
        ),
        "score_faixa": _enum("score_faixa", dados.get("score_faixa"), SCORE_FAIXAS),
    }


def converter_valor(nome: str, texto: Any) -> Any:
    """Converte o texto digitado numa retificação para o tipo do atributo."""
    if nome not in ATRIBUTOS:
        raise ErroValidacao(nome, "atributo fora do esquema da credencial KYC.")
    if nome in ("maior_de_18", "restricao_cadastral"):
        return _booleano(nome, texto)
    return str(texto).strip()
