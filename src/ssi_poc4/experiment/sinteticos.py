"""Geração de PII **sintética** com Faker (semente fixa), em vários formatos.

Nenhum dado real: CPF e CNPJ vêm do ``Faker("pt_BR")`` (dígitos verificadores
válidos, números fictícios), telefones são montados com DDD válido e número aleatório,
e-mails usam os domínios reservados do Faker (``example.com/org/net``) e chaves Pix
aleatórias são UUID v4.

Formatos por tipo (os mesmos em US19 e US27):

==========  ==================================================================
CPF/CNPJ    ``pontuado``, ``sem_pontuacao``, ``com_espacos``, ``embutido``, ``ofuscado``
TELEFONE    ``pontuado``, ``sem_pontuacao``, ``com_espacos``, ``internacional``, ``embutido``,
            ``ofuscado``
EMAIL       ``padrao``, ``maiusculas``, ``embutido``, ``ofuscado``
PIX         ``com_hifens``, ``sem_hifens``, ``maiusculas``, ``embutido``, ``ofuscado``
==========  ==================================================================

``embutido`` cola o valor a rótulos e pontuação, sem espaços (ex.: ``cpf:12345678909;``).
``ofuscado`` é uma escrita que as regras **não** cobrem de propósito (CPF/CNPJ com
sublinhados, celular sem DDD e sem separador, e-mail com "arroba", chave Pix com
espaços no lugar dos hífens): serve para medir o limite do detector (US27) e fica
fora da amostra padrão de US19 (:data:`FORMATOS_REALISTAS`).
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from faker import Faker

from ssi_poc4.agent.pii_detector import DDDS

FORMATOS: dict[str, tuple[str, ...]] = {
    "CPF": ("pontuado", "sem_pontuacao", "com_espacos", "embutido", "ofuscado"),
    "CNPJ": ("pontuado", "sem_pontuacao", "com_espacos", "embutido", "ofuscado"),
    "TELEFONE": (
        "pontuado",
        "sem_pontuacao",
        "com_espacos",
        "internacional",
        "embutido",
        "ofuscado",
    ),
    "EMAIL": ("padrao", "maiusculas", "embutido", "ofuscado"),
    "PIX": ("com_hifens", "sem_hifens", "maiusculas", "embutido", "ofuscado"),
}
FORMATOS_REALISTAS = {t: tuple(f for f in fs if f != "ofuscado") for t, fs in FORMATOS.items()}
ROTULO_EMBUTIDO = {
    "CPF": "cpf:",
    "CNPJ": "cnpj=",
    "TELEFONE": "tel:",
    "EMAIL": "email:",
    "PIX": "pix=",
}


@dataclass(frozen=True)
class PII:
    tipo: str
    formato: str
    texto: str  # como aparece na mensagem (inclui rótulo/pontuação no formato embutido)
    valor: str  # o dado em si, que não pode chegar ao LLM em claro


class GeradorPII:
    def __init__(self, seed: int = 42, locale: str = "pt_BR") -> None:
        self.rng = random.Random(seed)
        self.fake = Faker(locale)
        self.fake.seed_instance(seed)
        self._br = Faker("pt_BR")
        self._br.seed_instance(seed + 1)

    # -- valores canônicos -------------------------------------------------
    def cpf(self) -> str:
        return self._br.cpf()  # 000.000.000-00, DV válido

    def cnpj(self) -> str:
        return self._br.cnpj()  # 00.000.000/0000-00, DV válido

    def telefone(self) -> tuple[str, str]:
        ddd = self.rng.choice(sorted(DDDS))
        numero = "9" + "".join(str(self.rng.randrange(10)) for _ in range(8))
        return str(ddd), numero

    def email(self) -> str:
        usuario = re.sub(r"[^a-z0-9.]", "", self._br.user_name().lower()) or "titular"
        numero = self.rng.randrange(100)  # (mesma ordem de sorteio: resultados reproduzíveis)
        dominio = self.rng.choice(["example.com", "example.org", "example.net"])
        return f"{usuario}{numero}@{dominio}"

    def pix(self) -> str:
        return str(self._br.uuid4())

    # -- formatos ----------------------------------------------------------
    def gerar(self, tipo: str, formato: str | None = None, realista: bool = True) -> PII:
        formato = formato or self.rng.choice((FORMATOS_REALISTAS if realista else FORMATOS)[tipo])
        if formato not in FORMATOS[tipo]:
            raise ValueError(f"Formato {formato!r} não se aplica a {tipo}.")
        if tipo in ("CPF", "CNPJ"):
            base = self.cpf() if tipo == "CPF" else self.cnpj()
            digitos = re.sub(r"\D", "", base)
            if formato == "pontuado":
                valor = base
            elif formato in ("com_espacos", "ofuscado"):
                grupos = (3, 3, 3, 2) if tipo == "CPF" else (2, 3, 3, 4, 2)
                partes, i = [], 0
                for g in grupos:
                    partes.append(digitos[i : i + g])
                    i += g
                valor = (" " if formato == "com_espacos" else "_").join(partes)
            else:
                valor = digitos
        elif tipo == "TELEFONE":
            ddd, num = self.telefone()
            valor = {
                "pontuado": f"({ddd}) {num[:5]}-{num[5:]}",
                "sem_pontuacao": f"{ddd}{num}",
                "com_espacos": f"{ddd} {num[:5]} {num[5:]}",
                "internacional": f"+55 {ddd} {num[:5]}-{num[5:]}",
                "embutido": f"{ddd}{num}",
                "ofuscado": num,
            }[formato]
        elif tipo == "EMAIL":
            valor = self.email()
            if formato == "maiusculas":
                valor = valor.upper()
            elif formato == "ofuscado":
                valor = valor.replace("@", " arroba ")
        elif tipo == "PIX":
            valor = self.pix()
            if formato == "sem_hifens":
                valor = valor.replace("-", "")
            elif formato == "maiusculas":
                valor = valor.upper()
            elif formato == "ofuscado":
                valor = valor.replace("-", " ")
        else:
            raise ValueError(f"Tipo desconhecido: {tipo}")
        texto = f"{ROTULO_EMBUTIDO[tipo]}{valor};" if formato == "embutido" else valor
        return PII(tipo, formato, texto, valor)

    def nome(self, faker: Faker | None = None) -> str:
        return (faker or self.fake).name()
