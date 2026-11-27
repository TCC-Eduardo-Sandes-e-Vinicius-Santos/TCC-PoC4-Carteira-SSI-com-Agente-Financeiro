"""Métrica: Índice de Minimização de Dados (divulgação seletiva e forma mínima).

Índice = 1 - (atributos revelados ao verificador / atributos da credencial).

Método:

1. Num ambiente isolado, o titular recebe a credencial KYC (7 atributos: nome, CPF, data
   de nascimento, maior de 18, faixa de renda, restrição cadastral e faixa de score). O
   banco converte a renda em faixa e calcula o predicado de maioridade na emissão.
2. Para cada finalidade de :data:`FINALIDADES`, a fintech pede só os atributos de que
   precisa, o titular consente e apresenta, e a fintech verifica (a apresentação tem
   de ser válida).
3. Mede-se na apresentação **real** enviada: atributos revelados (disclosures
   SD-JWT) sobre o total de digests da credencial; e confere-se que nenhum valor não
   revelado aparece no que foi enviado.
4. Conta-se também quantos **valores exatos sensíveis** (data de nascimento, renda
   mensal) chegaram ao verificador, e em que forma cada atributo chegou ao **agente**
   de IA (predicado, faixa ou token; nunca o valor em claro de CPF ou nome).
5. Linha de base: uma credencial sem divulgação seletiva (todos os atributos, com renda
   e nascimento exatos), em que o índice é 0.

Uso::

    python -m ssi_poc4.experiment.minimizacao --saida notebooks/output
"""

from __future__ import annotations

import argparse
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ssi_poc4.experiment.ambiente import DADOS_SINTETICOS, Ambiente, artefatos_compilados, montar

# Finalidade -> atributos que a fintech precisa pedir para cumpri-la
FINALIDADES: dict[str, tuple[str, ...]] = {
    "Verificação de idade": ("maior_de_18",),
    "Análise de crédito": ("maior_de_18", "renda_faixa"),
    "Oferta de cartão personalizada": ("renda_faixa", "score_faixa"),
    "Análise de crédito com restrição": ("maior_de_18", "renda_faixa", "restricao_cadastral"),
    "Abertura de conta (KYC)": ("nome_completo", "cpf", "maior_de_18"),
}
# Valores exatos sensíveis: o que a minimização por predicado/faixa evita expor
EXATOS = {
    "data_nascimento": DADOS_SINTETICOS["data_nascimento"],
    "renda_mensal": str(DADOS_SINTETICOS["renda_mensal"]),
}


@dataclass
class ResultadoMinimizacao:
    por_finalidade: pd.DataFrame
    resumo: dict

    def para_dict(self) -> dict:
        return {
            "resumo": self.resumo,
            "por_finalidade": self.por_finalidade.to_dict(orient="records"),
        }


def _forma_ao_agente(amb: Ambiente, atributos, finalidade: str) -> tuple[str, int]:
    """Como cada atributo chega ao agente, e quantos chegam como valor em claro identificável."""
    from ssi_poc4.agent.token_vault import TokenVault
    from ssi_poc4.agent.tools import FerramentaAtributos

    vault = TokenVault()
    ferramenta = FerramentaAtributos(amb.carteira, amb.fintech.did, amb.infra, vault)
    formas, em_claro = [], 0
    for nome in atributos:
        r = ferramenta.solicitar_atributo(nome, finalidade)
        formas.append(f"{nome}={r.forma if r.liberado else 'negado'}")
        if r.liberado and r.forma not in ("predicado", "faixa", "token"):
            em_claro += 1
        if r.liberado and r.forma == "token" and not str(r.valor).startswith("<"):
            em_claro += 1
    vault.encerrar()
    return ", ".join(formas), em_claro


def _medir(amb: Ambiente, finalidade: str, atributos) -> dict:
    from ssi_poc4.credentials import sd

    recibo, apresentacao, resultado = amb.fluxo(atributos, finalidade)
    if not resultado.valido:
        raise RuntimeError(f"Apresentação inválida para {finalidade!r}: {resultado.motivo}")
    total = len(apresentacao["credencial"]["_sd"])
    revelados = sorted(sd.ler_disclosure(d)[1] for d in apresentacao["disclosures"])
    enviado = json.dumps(apresentacao, ensure_ascii=False)
    nao_revelados = [n for n in amb.carteira.atributos if n not in revelados]
    vazados = [
        n
        for n in nao_revelados
        if str(amb.carteira.atributos[n]["valor"]) in enviado
        and not isinstance(amb.carteira.atributos[n]["valor"], bool)
    ]
    exatos = [k for k, v in EXATOS.items() if v in enviado]
    formas, em_claro_agente = _forma_ao_agente(amb, atributos, finalidade)
    return {
        "finalidade": finalidade,
        "atributos_credencial": total,
        "atributos_revelados": len(revelados),
        "revelados": ", ".join(revelados),
        "indice_minimizacao": round(1 - len(revelados) / total, 4),
        "nao_revelados_no_envio": len(vazados),
        "valores_exatos_expostos": len(exatos),
        "forma_ao_agente": formas,
        "valores_em_claro_ao_agente": em_claro_agente,
    }


def executar(artefatos: Path | None = None) -> ResultadoMinimizacao:
    with tempfile.TemporaryDirectory(prefix="ssi-metrica-minimizacao-") as tmp:
        pasta = Path(tmp)
        artefatos = artefatos if artefatos is not None else artefatos_compilados(pasta)
        amb = montar(pasta / "amb", artefatos)
        linhas = [_medir(amb, finalidade, attrs) for finalidade, attrs in FINALIDADES.items()]
        total = len(amb.credencial.credencial["_sd"])
    linhas.append(
        {
            "finalidade": "Linha de base: credencial sem divulgação seletiva",
            "atributos_credencial": total,
            "atributos_revelados": total,
            "revelados": "todos (com renda e nascimento exatos)",
            "indice_minimizacao": 0.0,
            "nao_revelados_no_envio": 0,
            "valores_exatos_expostos": len(EXATOS),
            "forma_ao_agente": "valores em claro",
            "valores_em_claro_ao_agente": total,
        }
    )
    df = pd.DataFrame(linhas)
    poc = df.iloc[:-1]
    resumo = {
        "finalidades": len(poc),
        "atributos_credencial": int(total),
        "indice_medio": round(float(poc["indice_minimizacao"].mean()), 4),
        "indice_minimo": float(poc["indice_minimizacao"].min()),
        "indice_maximo": float(poc["indice_minimizacao"].max()),
        "nao_revelados_no_envio": int(poc["nao_revelados_no_envio"].sum()),
        "valores_exatos_expostos": int(poc["valores_exatos_expostos"].sum()),
        "valores_em_claro_ao_agente": int(poc["valores_em_claro_ao_agente"].sum()),
        "indice_linha_de_base": 0.0,
    }
    return ResultadoMinimizacao(df, resumo)


def salvar(resultado: ResultadoMinimizacao, pasta: Path) -> list[Path]:
    pasta.mkdir(parents=True, exist_ok=True)
    arquivos = [pasta / "minimizacao_por_finalidade.csv", pasta / "minimizacao.json"]
    resultado.por_finalidade.to_csv(arquivos[0], index=False)
    arquivos[1].write_text(
        json.dumps(resultado.para_dict(), ensure_ascii=False, indent=2, default=int),
        encoding="utf-8",
    )
    return arquivos


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saida", type=Path, default=Path("notebooks/output"))
    args = ap.parse_args(argv)
    r = executar()
    colunas = ["finalidade", "atributos_revelados", "indice_minimizacao", "valores_exatos_expostos"]
    print(r.por_finalidade[colunas].to_string(index=False))
    print(json.dumps(r.resumo, ensure_ascii=False, indent=2))
    for arquivo in salvar(r, args.saida):
        print("gravado:", arquivo)


if __name__ == "__main__":
    main()
