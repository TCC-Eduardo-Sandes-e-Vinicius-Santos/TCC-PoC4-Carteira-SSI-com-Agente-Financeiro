"""Detecção determinística de PII em texto livre (US13, primeira camada do pipeline).

Tipos detectados, nesta ordem de prioridade (um trecho já reconhecido não é
reconhecido de novo por um tipo de prioridade menor):

1. ``CPF``: 11 dígitos, com ou sem pontuação/espaços, **com dígito verificador válido**;
2. ``CNPJ``: 14 posições numéricas ou **alfanuméricas** (formato que a Receita adota a
   partir de 2026), com dígitos verificadores válidos;
3. ``EMAIL``;
4. ``PIX``: chave aleatória (EVP, UUID v4, com ou sem hífens) e código "Pix copia e
   cola" (BR Code com ``br.gov.bcb.pix``). Chaves Pix que são CPF, CNPJ, e-mail ou
   telefone já são cobertas pelos outros tipos;
5. ``TELEFONE``: números brasileiros com DDD válido (com ou sem +55, parênteses,
   hífen ou espaços) e celulares de 9 dígitos sem DDD, desde que separados (``9xxxx-xxxx``);
6. ``NOME``: nome próprio logo após uma apresentação ("sou", "me chamo", "meu nome é",
   "aqui é", "nome:"), em qualquer escrita. Não é exigido pela US13, mas a auditoria de
   não discriminação (US27) mostrou que o nome no texto mudava o trecho recuperado da
   base pública; tokenizado, ele deixa de influenciar o atendimento.

A validação do dígito verificador reduz falsos positivos (uma sequência qualquer de
11 dígitos não vira CPF), e a ordem de prioridade evita que um CPF sem pontuação seja
lido como telefone. O detector não usa rede nem modelo: roda antes de qualquer
texto chegar ao LLM. Limites conhecidos (medidos em US19/US27): PII escrita por
extenso, ofuscada ("arroba", dígitos separados por letras) ou com DV errado não é
detectada.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

TIPOS = ("CPF", "CNPJ", "EMAIL", "PIX", "TELEFONE", "NOME")

# DDDs atribuídos pela Anatel
DDDS = frozenset(
    [11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 24, 27, 28]
    + [31, 32, 33, 34, 35, 37, 38, 41, 42, 43, 44, 45, 46, 47, 48, 49]
    + [51, 53, 54, 55, 61, 62, 63, 64, 65, 66, 67, 68, 69, 71, 73, 74, 75, 77, 79]
    + [81, 82, 83, 84, 85, 86, 87, 88, 89, 91, 92, 93, 94, 95, 96, 97, 98, 99]
)

_SEP = r"[.\s-]?"
_RE_CPF = re.compile(rf"(?<!\d)\d{{3}}{_SEP}\d{{3}}{_SEP}\d{{3}}[.\s/-]?\d{{2}}(?!\d)")
_RE_CNPJ = re.compile(
    r"(?<![0-9A-Za-z])[0-9A-Z]{2}[.\s]?[0-9A-Z]{3}[.\s]?[0-9A-Z]{3}[/\s.-]?[0-9A-Z]{4}[\s.-]?\d{2}"
    r"(?![0-9A-Za-z])"
)
_RE_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
    r"(?![A-Za-z0-9-])"
)
_HEX = "[0-9a-fA-F]"
_RE_PIX_EVP = re.compile(
    rf"(?<![0-9a-fA-F-]){_HEX}{{8}}-?{_HEX}{{4}}-?4{_HEX}{{3}}-?[89abAB]{_HEX}{{3}}-?{_HEX}{{12}}"
    r"(?![0-9a-fA-F-])"
)
_RE_PIX_BRCODE = re.compile(r"000201[\s\S]{10,512}?6304[0-9A-Fa-f]{4}")
_RE_TELEFONE = re.compile(
    r"(?<![\w+])"
    r"(?:(?P<pais>\+\s?55|55)[\s.-]?)?"
    r"(?:\(\s?(?P<ddd_p>0?\d{2})\s?\)|(?P<ddd>0?\d{2}))"
    r"[\s.-]?"
    r"(?P<num>9\d{4}[\s.-]?\d{4}|[2-5]\d{3}[\s.-]?\d{4})"
    r"(?!\w)"
)
_RE_CELULAR_SEM_DDD = re.compile(r"(?<![\w+])9\d{4}[\s-]\d{4}(?!\w)")
_RE_APRESENTACAO = re.compile(
    r"\b(?:meu nome (?:é|e)|me chamo|sou o|sou a|sou|aqui (?:é|e)(?: o| a)?|nome\s*:)\s+",
    re.IGNORECASE,
)
# Pronomes de tratamento e títulos abreviados antes do nome (Sr., Dra., Mr., Univ.Prof., Dkt.)
_RE_TITULO = re.compile(r"(?:[A-Za-zÀ-ÖØ-öø-ÿ]{1,6}\.-?\s*)+")
_JUNCOES = "'’-\u200c\u200d"  # apóstrofo, hífen, ZWNJ e ZWJ (devanágari, persa)
PARTICULAS = frozenset(
    {"da", "de", "do", "das", "dos", "e", "di", "du", "del", "della", "la", "le", "y"}
    | {"van", "von", "der", "den", "zu", "zur", "auch", "genannt"}
    | {"bin", "bint", "al", "el"}
)
MAX_PALAVRAS_NOME = 8


@dataclass(frozen=True)
class Entidade:
    """Trecho de PII encontrado: ``texto[inicio:fim] == valor``."""

    tipo: str
    inicio: int
    fim: int
    valor: str


# --------------------------------------------------------------------------- #
# Validadores
# --------------------------------------------------------------------------- #
def cpf_valido(texto: str) -> bool:
    d = re.sub(r"\D", "", texto)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for pos in (9, 10):
        soma = sum(int(d[i]) * (pos + 1 - i) for i in range(pos))
        if (soma * 10) % 11 % 10 != int(d[pos]):
            return False
    return True


def _dv_cnpj(base: str) -> str:
    """Dois DVs do CNPJ (numérico ou alfanumérico): valor de cada posição = ord - 48."""
    valores = [ord(c) - 48 for c in base]
    for pesos in ((5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2), (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)):
        resto = sum(v * p for v, p in zip(valores, pesos, strict=True)) % 11
        valores.append(0 if resto < 2 else 11 - resto)
    return f"{valores[-2]}{valores[-1]}"


def cnpj_valido(texto: str) -> bool:
    c = re.sub(r"[^0-9A-Za-z]", "", texto).upper()
    if len(c) != 14 or not c[-2:].isdigit() or not re.fullmatch(r"[0-9A-Z]{12}\d{2}", c):
        return False
    if c.isdigit() and c == c[0] * 14:
        return False
    return _dv_cnpj(c[:12]) == c[-2:]


def _telefone_valido(m: re.Match[str]) -> bool:
    ddd = (m.group("ddd_p") or m.group("ddd") or "").lstrip("0")
    return len(ddd) == 2 and int(ddd) in DDDS


def normalizar(tipo: str, valor: str) -> str:
    """Forma canônica do valor (para o mesmo dado receber o mesmo token)."""
    if tipo in ("CPF", "TELEFONE"):
        digitos = re.sub(r"\D", "", valor)
        if tipo == "TELEFONE":
            if len(digitos) > 11 and digitos.startswith("55"):
                digitos = digitos[2:]
            digitos = digitos.lstrip("0")
        return digitos
    if tipo == "CNPJ":
        return re.sub(r"[^0-9A-Za-z]", "", valor).upper()
    if tipo in ("EMAIL", "NOME"):
        return " ".join(valor.split()).casefold()
    if tipo == "PIX":
        compacto = re.sub(r"\s", "", valor)
        return compacto.replace("-", "").lower() if len(compacto) <= 36 else compacto
    return valor


def _fim_palavra(texto: str, pos: int) -> int | None:
    """Fim da palavra que começa em ``pos``: letras e marcas combinantes (acentos,
    sinais vocálicos do devanágari, *shadda* do árabe), apóstrofo, hífen e ZWJ/ZWNJ."""
    if pos >= len(texto) or unicodedata.category(texto[pos])[0] not in "LM":
        return None
    fim = pos
    while fim < len(texto) and (
        unicodedata.category(texto[fim])[0] in "LM" or texto[fim] in _JUNCOES
    ):
        fim += 1
    return fim


def _inicia_nome(palavra: str) -> bool:
    """Maiúscula (escritas com caixa) ou letra sem caixa (CJK, árabe, devanágari...)."""
    c = palavra[0]
    if unicodedata.category(c)[0] == "M":  # escrita sem caixa iniciada por sinal vocálico
        return True
    return c.isupper() or (c.isalpha() and c.lower() == c.upper())


def _nomes(texto: str) -> list[tuple[int, int]]:
    trechos = []
    for m in _RE_APRESENTACAO.finditer(texto):
        titulo = _RE_TITULO.match(texto, m.end())
        pos, inicio, fim, palavras = (titulo.end() if titulo else m.end()), None, None, 0
        while palavras < MAX_PALAVRAS_NOME:
            fim_palavra = _fim_palavra(texto, pos)
            if fim_palavra is None:
                break
            palavra = texto[pos:fim_palavra]
            if _inicia_nome(palavra):
                inicio = pos if inicio is None else inicio
                fim = fim_palavra
            elif not (inicio is not None and palavra.lower() in PARTICULAS):
                break
            palavras += 1
            if len(palavra) == 1 and texto[fim_palavra : fim_palavra + 1] == ".":
                fim_palavra += 1  # inicial no meio do nome: "Hans D. Täsche"
                fim = fim_palavra
            espaco = re.match(r"[ \t\u3000]+", texto[fim_palavra:])
            if not espaco:
                break
            pos = fim_palavra + espaco.end()
        # Sobrenome alternativo entre parênteses: "Mukhtar Ajarmeh (Al-Ajarmeh)"
        parenteses = re.match(r"\s*\(([^()\n]{1,60})\)", texto[fim:]) if fim else None
        if parenteses and all(_inicia_nome(w) for w in parenteses.group(1).split()):
            fim += parenteses.end()
        if inicio is not None:
            trechos.append((inicio, fim))
    return trechos


# --------------------------------------------------------------------------- #
# Detecção
# --------------------------------------------------------------------------- #
def _candidatos(texto: str) -> list[Entidade]:
    achados: list[Entidade] = []

    def add(tipo: str, m: re.Match[str]) -> None:
        achados.append(Entidade(tipo, m.start(), m.end(), m.group(0)))

    for m in _RE_CPF.finditer(texto):
        if cpf_valido(m.group(0)):
            add("CPF", m)
    for m in _RE_CNPJ.finditer(texto):
        if cnpj_valido(m.group(0)):
            add("CNPJ", m)
    for m in _RE_EMAIL.finditer(texto):
        add("EMAIL", m)
    for m in _RE_PIX_BRCODE.finditer(texto):
        if "br.gov.bcb.pix" in m.group(0).lower():
            add("PIX", m)
    for m in _RE_PIX_EVP.finditer(texto):
        add("PIX", m)
    for m in _RE_TELEFONE.finditer(texto):
        if _telefone_valido(m):
            add("TELEFONE", m)
    for m in _RE_CELULAR_SEM_DDD.finditer(texto):
        add("TELEFONE", m)
    for inicio, fim in _nomes(texto):
        achados.append(Entidade("NOME", inicio, fim, texto[inicio:fim]))
    return achados


def detectar(texto: str) -> list[Entidade]:
    """PII encontrada em ``texto``, sem sobreposição, em ordem de posição."""
    if not texto:
        return []
    prioridade = {t: i for i, t in enumerate(TIPOS)}
    escolhidos: list[Entidade] = []
    # Prioridade do tipo e, no empate, o trecho mais longo.
    for e in sorted(
        _candidatos(texto), key=lambda e: (prioridade[e.tipo], -(e.fim - e.inicio), e.inicio)
    ):
        if all(e.fim <= o.inicio or e.inicio >= o.fim for o in escolhidos):
            escolhidos.append(e)
    return sorted(escolhidos, key=lambda e: e.inicio)


def contem_pii(texto: str) -> bool:
    return bool(detectar(texto))
