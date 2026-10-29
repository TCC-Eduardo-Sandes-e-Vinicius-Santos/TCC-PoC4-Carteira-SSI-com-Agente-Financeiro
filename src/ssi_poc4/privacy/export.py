"""Meus dados e exportação completa (US24, PPSI 25.4 e 19.2).

:func:`meus_dados` reúne tudo o que a carteira guarda sobre o titular (atributos,
credenciais com suas *disclosures*, recibos de consentimento, histórico de acessos e
eventos) e, para cada operação de tratamento, a finalidade, a forma (hipótese legal
e dados) e o prazo de retenção, lidos de ``docs/conformidade/registro-de-operacoes.yaml``.
A tela "Meus dados" mostra exatamente esse conteúdo, e :func:`exportar_json` o
exporta, gratuitamente, em JSON (credenciais no modelo W3C VC 2.0).

Segredos (chave privada, segredo TOTP, *vault*) não entram no JSON legível: eles só
saem na exportação cifrada da carteira (US05), que também está disponível.
"""

from __future__ import annotations

import json
from typing import Any

import yaml

from ssi_poc4 import paths
from ssi_poc4.identity.wallet_store import Carteira, agora_utc

FORMATO = "ssi-poc4-meus-dados"
VERSAO = 1


def operacoes_de_tratamento() -> list[dict[str, Any]]:
    """Finalidade, forma e retenção de cada operação (registro de operações)."""
    registro = yaml.safe_load(
        paths.conformidade_doc("registro-de-operacoes.yaml").read_text(encoding="utf-8")
    )
    return [
        {
            "id": op["id"],
            "nome": op["nome"],
            "finalidade": op["finalidade"],
            "hipotese_legal": op.get("hipotese_legal"),
            "dados": op.get("dados", []),
            "retencao": op.get("retencao"),
            "descarte": op.get("descarte"),
        }
        for op in registro.get("operacoes", [])
    ]


def meus_dados(carteira: Carteira) -> dict[str, Any]:
    """Tudo o que a tela "Meus dados" exibe."""
    return {
        "titular": carteira.did,
        "atributos": [
            {
                "nome": nome,
                "valor": dados.get("valor"),
                "oculto": bool(dados.get("oculto")),
                "origem": dados.get("origem") or "autodeclarado",
                "atualizado_em": dados.get("atualizado_em"),
            }
            for nome, dados in carteira.atributos.items()
        ],
        "credenciais": [
            {"credencial": cred, "disclosures": list(carteira.disclosures.get(cred.get("id"), []))}
            for cred in carteira.credenciais
        ],
        "consentimentos": [
            {
                "hash": item.get("hash"),
                "status": item.get("status"),
                "revogado_em": item.get("revogado_em"),
                "recibo": item.get("recibo"),
            }
            for item in carteira.consentimentos
        ],
        "acessos": [dict(item) for item in carteira.acessos],
        "historico": [dict(item) for item in carteira.historico],
        "aviso_aceito": carteira.aviso_aceito,
        "verificadores_bloqueados": list(carteira.verificadores_bloqueados),
        "tratamentos": operacoes_de_tratamento(),
    }


def exportar_json(carteira: Carteira) -> bytes:
    """Exportação gratuita e completa em JSON legível (sem segredos de autenticação)."""
    conteudo = {
        "formato": FORMATO,
        "versao": VERSAO,
        "gerado_em": agora_utc(),
        "observacao": (
            "Credenciais no modelo W3C VC 2.0 com disclosures SD-JWT. Chave privada e "
            "segredo TOTP não fazem parte deste arquivo; use a exportação cifrada da "
            "carteira para levar a identidade a outro dispositivo."
        ),
        **meus_dados(carteira),
    }
    texto = json.dumps(conteudo, ensure_ascii=False, indent=2)
    if carteira.chave_privada[2:] in texto or carteira.segredo_totp in texto:
        raise RuntimeError("Exportação legível não pode conter segredos de autenticação.")
    return texto.encode("utf-8")
