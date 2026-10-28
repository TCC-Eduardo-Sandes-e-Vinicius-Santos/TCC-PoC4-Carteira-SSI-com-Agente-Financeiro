"""Histórico de acessos da carteira e trilha no ``AuditLog`` (US03, US11).

Cada apresentação gera um evento de acesso local: verificador, finalidade, nomes dos
atributos revelados, hash do recibo, data e um sal aleatório. O hash do evento vai
no vínculo assinado pelo titular e é registrado pelo verificador no ``AuditLog``
depois de uma verificação bem-sucedida. O evento não tem valores de atributos.

:func:`conferir` recalcula o hash de cada evento local (integridade do histórico) e
consulta a cadeia (o acesso foi confirmado pelo verificador?).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Any

from ssi_poc4.chain.consentimento import LogAuditoria
from ssi_poc4.credentials import sd
from ssi_poc4.identity.wallet_store import Carteira


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_evento(evento: Mapping[str, Any]) -> str:
    return "0x" + hashlib.sha256(sd.canonico(dict(evento))).hexdigest()


def criar_evento(
    *,
    verificador: str,
    finalidade: str,
    atributos: Iterable[str],
    hash_recibo: str,
    agora: int,
) -> dict[str, Any]:
    return {
        "tipo": "acesso",
        "verificador": verificador,
        "finalidade": finalidade,
        "atributos": sorted(atributos),
        "recibo": hash_recibo,
        "data": _iso(agora),
        "sal": sd.gerar_sal(),  # torna o hash imprevisível sem o histórico local
    }


def registrar_local(carteira: Carteira, evento: Mapping[str, Any]) -> str:
    h = hash_evento(evento)
    carteira.acessos.append({"hash": h, "evento": dict(evento)})
    return h


def conferir(carteira: Carteira, auditoria: LogAuditoria) -> list[dict[str, Any]]:
    """Situação de cada acesso: íntegro localmente e/ou confirmado na cadeia."""
    linhas = []
    for item in carteira.acessos:
        evento = item.get("evento") or {}
        integro = hash_evento(evento) == item.get("hash")
        registro = auditoria.registro(item["hash"]) if integro else None
        linhas.append(
            {
                "hash": item.get("hash"),
                "verificador": evento.get("verificador"),
                "finalidade": evento.get("finalidade"),
                "atributos": evento.get("atributos", []),
                "data": evento.get("data"),
                "integro": integro,
                "na_cadeia": registro is not None,
                "registrado_em": registro[1] if registro else None,
            }
        )
    return linhas


def historico_consistente(carteira: Carteira, auditoria: LogAuditoria) -> bool:
    """Todos os eventos locais estão íntegros e cada hash local está no ``AuditLog``."""
    linhas = conferir(carteira, auditoria)
    return all(linha["integro"] and linha["na_cadeia"] for linha in linhas)
