"""Ferramenta do agente: ``solicitar_atributo(nome, finalidade)`` (US14).

O agente de atendimento age em nome da fintech e segue **as mesmas regras de um
verificador humano**: só obtém um atributo do titular se houver recibo de
consentimento para aquele verificador, finalidade e atributo **e** se esse recibo
estiver vigente no ``ConsentRegistry`` (consultado a cada chamada, então revogação,
expiração ou DID desativado bloqueiam na hora). A credencial de origem também não
pode estar revogada no ``CredentialStatus``.

Mesmo com consentimento, o agente recebe só o **mínimo necessário**
(:data:`FORMA_MINIMA`): predicados e faixas vão como estão; CPF e nome vão como
token do *vault* (o LLM pode se referir a eles, mas não os vê); a data de
nascimento nunca é liberada (o predicado ``maior_de_18`` a substitui).

Cada chamada gera um evento no histórico local da carteira com o nome do
atributo, a finalidade e o resultado, nunca o valor.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from ssi_poc4.agent.token_vault import TokenVault
from ssi_poc4.consent import recibos
from ssi_poc4.credentials import holder, schema, sd
from ssi_poc4.identity.wallet_store import Carteira

NOME_FERRAMENTA = "solicitar_atributo"
LIBERADO, NEGADO = "liberado", "negado"

# Forma em que cada atributo chega ao agente (minimização, US14)
FORMA_MINIMA: dict[str, str | None] = {
    "maior_de_18": "predicado",
    "restricao_cadastral": "predicado",
    "renda_faixa": "faixa",
    "score_faixa": "faixa",
    "cpf": "token",
    "nome_completo": "token",
    "data_nascimento": None,  # nunca: use maior_de_18
}
TIPO_TOKEN = {"cpf": "CPF", "nome_completo": "NOME"}

DESCRICAO = (
    "Solicita um atributo do titular para uma finalidade. Só é liberado com consentimento "
    "vigente no ConsentRegistry; o valor vem na forma mínima (faixa, sim/não ou token). "
    f"Atributos: {', '.join(schema.ATRIBUTOS)}."
)


# Assuntos que dependem de um dado do titular. Fora deles, o agente nem recebe a
# ferramenta (minimização: perguntas gerais e saudações não abrem acesso a atributos).
_RE_ASSUNTO_PESSOAL = re.compile(
    r"\b(credito|emprestimo|financiamento|cartao|limite|renda|salario|ganho|score|"
    r"restric|nome( completo)?|cpf|idade|maior de|maioridade|nascimento|aniversario|"
    r"meus dados|meu cadastro|perfil|elegivel|aprovad|posso pedir|consigo)"
)


FINALIDADE_PADRAO = "análise de crédito"
# Assunto da pergunta -> atributos que a respondem (usado pela consulta automática do
# agente e pelo modelo simulado).
ATRIBUTOS_POR_ASSUNTO: list[tuple[str, tuple[str, ...]]] = [
    (r"\b(credito|emprestimo|cartao|limite|financiamento)\b", ("maior_de_18", "renda_faixa")),
    (r"\b(minha|qual (e )?a) (faixa de )?renda\b", ("renda_faixa",)),
    (r"\bscore\b", ("score_faixa",)),
    (r"\brestric", ("restricao_cadastral",)),
    (r"\b(maior de idade|maioridade|maior de 18)\b", ("maior_de_18",)),
    (r"\b(data de nascimento|quando nasci|minha idade)\b", ("data_nascimento",)),
    (r"\b(meu nome|nome completo)\b", ("nome_completo",)),
    (r"\b(qual|consulte|confira|verifique)\b.*\bmeu cpf\b", ("cpf",)),
]
_RE_TOKEN = re.compile(r"<[A-Z]+_\d+>")


def _simples(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def atributos_da_pergunta(texto: str) -> list[str]:
    """Atributos de que a pergunta (tokenizada) trata, na ordem em que aparecem nas regras."""
    alvo = _simples(_RE_TOKEN.sub(" ", texto))
    atributos: list[str] = []
    for padrao, nomes in ATRIBUTOS_POR_ASSUNTO:
        if re.search(padrao, alvo):
            atributos += [n for n in nomes if n not in atributos]
    return atributos


def pode_precisar_de_atributo(texto: str) -> bool:
    """A pergunta (tokenizada) trata de algo que depende de um atributo do titular?"""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return bool(_RE_ASSUNTO_PESSOAL.search(sem_acento))


@dataclass(frozen=True)
class ResultadoFerramenta:
    status: str
    atributo: str
    finalidade: str
    valor: Any = None
    forma: str | None = None
    motivo: str = ""

    @property
    def liberado(self) -> bool:
        return self.status == LIBERADO

    def para_llm(self) -> str:
        """Conteúdo da ``ToolMessage`` (JSON compacto, sem PII em claro)."""
        return json.dumps(
            {k: v for k, v in asdict(self).items() if v not in (None, "")}, ensure_ascii=False
        )


def normalizar_finalidade(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore")
    return " ".join(sem_acento.decode().casefold().split())


class FerramentaAtributos:
    """Libera atributos da carteira ao agente, condicionado ao consentimento on-chain."""

    def __init__(
        self,
        carteira: Carteira,
        verificador: str,
        infra: Any,
        vault: TokenVault,
        relogio: Callable[[], int] | None = None,
    ) -> None:
        self.carteira = carteira
        self.verificador = verificador
        self.infra = infra
        self.vault = vault
        self.relogio = relogio or infra.cliente.timestamp
        self.chamadas: list[ResultadoFerramenta] = []

    # ------------------------------------------------------------------ #
    def _recibo(self, nome: str, finalidade: str, agora: int) -> dict[str, Any] | None:
        alvo = normalizar_finalidade(finalidade)
        for item in reversed(self.carteira.consentimentos):
            r = item.get("recibo") or {}
            if (
                recibos.vigente_localmente(item, agora)
                and r.get("verificador") == self.verificador
                and normalizar_finalidade(r.get("finalidade", "")) == alvo
                and nome in r.get("atributos", [])
            ):
                return item
        return None

    def finalidades_vigentes(self) -> list[str]:
        """Finalidades com recibo vigente para este verificador (como o titular as aprovou)."""
        agora = self.relogio()
        vistas: dict[str, str] = {}
        for item in reversed(self.carteira.consentimentos):
            r = item.get("recibo") or {}
            if recibos.vigente_localmente(item, agora) and r.get("verificador") == self.verificador:
                vistas.setdefault(normalizar_finalidade(r.get("finalidade", "")), r["finalidade"])
        return list(vistas.values())

    def _valor_da_credencial(self, nome: str) -> tuple[bool, Any]:
        """(encontrado, valor) a partir de uma credencial não revogada da carteira."""
        for cred in reversed(self.carteira.credenciais):
            cid = cred.get("id")
            if nome not in holder.atributos_apresentaveis(self.carteira, cid):
                continue
            estado = self.infra.status.estado(sd.hash_credencial(cred))
            if estado.revogada or not estado.ancorada:
                continue
            _, _, valor = sd.ler_disclosure(holder.disclosures_por_nome(self.carteira, cid)[nome])
            return True, valor
        return False, None

    def _negar(self, nome: str, finalidade: str, motivo: str) -> ResultadoFerramenta:
        return ResultadoFerramenta(NEGADO, nome, finalidade, motivo=motivo)

    def solicitar_atributo(self, nome: str, finalidade: str) -> ResultadoFerramenta:
        nome = str(nome or "").strip()
        finalidade = str(finalidade or "").strip()
        resultado = self._avaliar(nome, finalidade)
        self.chamadas.append(resultado)
        self.carteira.registrar_evento(
            "atributo_solicitado_pelo_agente",
            atributo=nome if nome in schema.ATRIBUTOS else "desconhecido",
            finalidade=finalidade,
            resultado=resultado.status,
        )
        return resultado

    def _avaliar(self, nome: str, finalidade: str) -> ResultadoFerramenta:
        if nome not in schema.ATRIBUTOS:
            return self._negar(nome, finalidade, f"Atributo desconhecido: {nome!r}.")
        if not finalidade:
            return self._negar(nome, finalidade, "Informe a finalidade.")
        forma = FORMA_MINIMA[nome]
        if forma is None:
            return self._negar(
                nome,
                finalidade,
                "Atributo não liberado ao agente (minimização): use maior_de_18.",
            )
        agora = self.relogio()
        item = self._recibo(nome, finalidade, agora)
        if item is None:
            return self._negar(
                nome,
                finalidade,
                "Sem consentimento vigente do titular para este atributo e finalidade. "
                "É preciso pedir autorização ao titular.",
            )
        if not self.infra.consentimentos.vigente(item["hash"], self.verificador):
            return self._negar(
                nome,
                finalidade,
                "Consentimento não vigente no ConsentRegistry (revogado, expirado, ainda "
                "não registrado ou DID desativado). É preciso pedir autorização ao titular.",
            )
        encontrado, valor = self._valor_da_credencial(nome)
        if not encontrado:
            return self._negar(
                nome, finalidade, "Atributo indisponível (oculto, excluído ou credencial revogada)."
            )
        if forma == "token":
            valor = self.vault.token_para(TIPO_TOKEN[nome], str(valor))
        return ResultadoFerramenta(LIBERADO, nome, finalidade, valor=valor, forma=forma)

    # ------------------------------------------------------------------ #
    def como_ferramenta(self):
        """A ferramenta no formato LangChain (para ``bind_tools``)."""
        from langchain_core.tools import StructuredTool

        # Opções fechadas (JSON Schema "enum"): nomes exatos dos atributos e só as
        # finalidades que o titular aprovou. Modelos pequenos erram menos e não "inventam"
        # outra finalidade; a checagem de consentimento continua valendo de qualquer forma.
        finalidades = self.finalidades_vigentes() or [FINALIDADE_PADRAO]
        esquema = {
            "type": "object",
            "properties": {
                "nome": {
                    "type": "string",
                    "enum": list(schema.ATRIBUTOS),
                    "description": "Atributo do titular.",
                },
                "finalidade": {
                    "type": "string",
                    "enum": finalidades,
                    "description": "Finalidade aprovada pelo titular.",
                },
            },
            "required": ["nome", "finalidade"],
        }

        def solicitar_atributo(nome: str, finalidade: str) -> str:
            return self.solicitar_atributo(nome, finalidade).para_llm()

        return StructuredTool.from_function(
            solicitar_atributo, name=NOME_FERRAMENTA, description=DESCRICAO, args_schema=esquema
        )
