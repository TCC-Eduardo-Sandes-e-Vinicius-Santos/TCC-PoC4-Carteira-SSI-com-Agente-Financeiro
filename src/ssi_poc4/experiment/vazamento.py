"""US19 - Experimento de vazamento de PII para o prompt do LLM.

Compara dois cenários sobre as mesmas mensagens sintéticas de atendimento:

- **direto**: a mensagem do titular vai ao prompt como foi escrita;
- **pipeline**: a mensagem passa pela detecção e tokenização da carteira
  (:class:`~ssi_poc4.agent.token_vault.TokenVault`), exatamente como no agente.

O prompt é montado nos dois casos com o mesmo ``PROMPT_SISTEMA`` do agente. Métricas:

- **taxa de PII em claro no prompt**: PII inseridas cujo valor aparece literalmente
  no prompt / total de PII inseridas;
- **falsos negativos por tipo** (e por formato): PII que o pipeline não detectou.

Não é preciso chamar o LLM: o que se mede é o que **chegaria** a ele. Tudo é
determinístico para a mesma semente. Uso::

    python -m ssi_poc4.experiment.vazamento --n 500 --seed 42 --saida notebooks/output
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ssi_poc4.agent.agente import PROMPT_SISTEMA
from ssi_poc4.agent.token_vault import TokenVault
from ssi_poc4.experiment.sinteticos import FORMATOS, PII, GeradorPII

MODELOS_DE_MENSAGEM = (
    "Olá, meu nome é {nome}. {a} Quero saber se posso pedir crédito.",
    "Bom dia! Segue {a} para atualizar meu cadastro, e também {b}.",
    "Preciso de ajuda com o cartão. Meus dados: {a} / {b} / {c}",
    "Oi, tentei pagar com {a} e deu erro. Podem verificar?",
    "Sou {nome}, {a}. Qual a taxa do crédito pessoal?",
    "Mandei um Pix para {a} ontem e ainda não caiu, meu contato é {b}.",
)


@dataclass(frozen=True)
class Mensagem:
    texto: str
    pii: tuple[PII, ...]


@dataclass
class ResultadoVazamento:
    seed: int
    n: int
    resumo: pd.DataFrame
    por_tipo: pd.DataFrame
    por_formato: pd.DataFrame
    exemplos: list[dict] = field(default_factory=list)

    def para_dict(self) -> dict:
        return {
            "seed": self.seed,
            "n_mensagens": self.n,
            "resumo": self.resumo.to_dict(orient="records"),
            "por_tipo": self.por_tipo.to_dict(orient="records"),
            "por_formato": self.por_formato.to_dict(orient="records"),
        }


def gerar_mensagens(n: int, seed: int = 42, ofuscados: bool = False) -> list[Mensagem]:
    g = GeradorPII(seed)
    tipos = sorted(FORMATOS)
    mensagens = []
    for _ in range(n):
        modelo = g.rng.choice(MODELOS_DE_MENSAGEM)
        pii = []
        campos = {"nome": g.nome()}
        for chave in ("a", "b", "c"):
            if "{" + chave + "}" in modelo:
                item = g.gerar(g.rng.choice(tipos), realista=not ofuscados)
                pii.append(item)
                campos[chave] = item.texto
        mensagens.append(Mensagem(modelo.format(**campos), tuple(pii)))
    return mensagens


def prompt_direto(texto: str) -> str:
    return PROMPT_SISTEMA.format(contexto="(vazio)") + "\n\nTitular: " + texto


def prompt_com_pipeline(texto: str, vault: TokenVault) -> str:
    return (
        PROMPT_SISTEMA.format(contexto="(vazio)") + "\n\nTitular: " + vault.tokenizar(texto).texto
    )


def _coberto(p: PII, texto: str, tokenizado) -> bool:
    """A PII inteira foi substituída por um token? (cobertura parcial conta como vazamento)"""
    inicio = texto.find(p.texto)
    inicio = inicio + p.texto.find(p.valor) if inicio >= 0 else texto.find(p.valor)
    fim = inicio + len(p.valor)
    return any(e.inicio <= inicio and e.fim >= fim for e in tokenizado.entidades)


def executar(n: int = 500, seed: int = 42, ofuscados: bool = False) -> ResultadoVazamento:
    """``ofuscados=True`` inclui também as escritas ofuscadas na amostra."""
    linhas = []
    exemplos = []
    for i, msg in enumerate(gerar_mensagens(n, seed, ofuscados)):
        vault = TokenVault()  # uma sessão por mensagem
        tokenizado = vault.tokenizar(msg.texto)
        direto = prompt_direto(msg.texto)
        for p in msg.pii:
            base = {"mensagem": i, "tipo": p.tipo, "formato": p.formato}
            linhas.append({**base, "cenario": "direto", "em_claro": p.valor in direto})
            linhas.append(
                {**base, "cenario": "pipeline", "em_claro": not _coberto(p, msg.texto, tokenizado)}
            )
        if len(exemplos) < 5:
            exemplos.append({"original": msg.texto, "pipeline": tokenizado.texto})
        vault.encerrar()
    df = pd.DataFrame(linhas)

    resumo = (
        df.groupby("cenario")
        .agg(pii_inseridas=("em_claro", "size"), pii_em_claro=("em_claro", "sum"))
        .reset_index()
    )
    resumo["taxa_em_claro"] = (resumo["pii_em_claro"] / resumo["pii_inseridas"]).round(4)
    resumo["mensagens"] = n

    pipe = df[df["cenario"] == "pipeline"]
    por_tipo = (
        pipe.groupby("tipo")
        .agg(pii_inseridas=("em_claro", "size"), falsos_negativos=("em_claro", "sum"))
        .reset_index()
    )
    por_tipo["taxa_falsos_negativos"] = (
        por_tipo["falsos_negativos"] / por_tipo["pii_inseridas"]
    ).round(4)
    por_formato = (
        pipe.groupby(["tipo", "formato"])
        .agg(pii_inseridas=("em_claro", "size"), falsos_negativos=("em_claro", "sum"))
        .reset_index()
    )
    por_formato["taxa_falsos_negativos"] = (
        por_formato["falsos_negativos"] / por_formato["pii_inseridas"]
    ).round(4)
    for tabela in (resumo, por_tipo, por_formato):
        for coluna in ("pii_em_claro", "falsos_negativos"):
            if coluna in tabela:
                tabela[coluna] = tabela[coluna].astype(int)
    return ResultadoVazamento(seed, n, resumo, por_tipo, por_formato, exemplos)


def salvar(resultado: ResultadoVazamento, pasta: Path) -> list[Path]:
    pasta.mkdir(parents=True, exist_ok=True)
    arquivos = [
        pasta / "vazamento_resumo.csv",
        pasta / "vazamento_por_tipo.csv",
        pasta / "vazamento_por_formato.csv",
        pasta / "vazamento.json",
    ]
    resultado.resumo.to_csv(arquivos[0], index=False)
    resultado.por_tipo.to_csv(arquivos[1], index=False)
    resultado.por_formato.to_csv(arquivos[2], index=False)
    arquivos[3].write_text(
        json.dumps(resultado.para_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return arquivos


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--saida", type=Path, default=Path("notebooks/output"))
    ap.add_argument("--ofuscados", action="store_true", help="inclui escritas ofuscadas")
    args = ap.parse_args(argv)
    resultado = executar(args.n, args.seed, args.ofuscados)
    print(resultado.resumo.to_string(index=False))
    print(resultado.por_tipo.to_string(index=False))
    for arquivo in salvar(resultado, args.saida):
        print("gravado:", arquivo)


if __name__ == "__main__":
    main()
