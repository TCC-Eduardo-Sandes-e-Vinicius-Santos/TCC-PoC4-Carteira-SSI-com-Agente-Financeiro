"""Retenção e expurgo automático (US25, PPSI 23.7).

Prazos em ``config/retencao.yaml`` (seção ``prazos_dias``):

- ``recibo_consentimento_pos_expiracao``: recibos revogados ou expirados ficam na
  carteira por esse prazo, contado do fim do consentimento, e depois são apagados;
- ``historico_acessos``: eventos de acesso e do histórico local mais antigos são apagados;
- ``dados_no_verificador_apos_fim_do_consentimento``: o verificador apaga o que recebeu
  esse prazo depois de o consentimento acabar (revogado, expirado ou DID desativado);
  ``0`` = expurgo imediato.

Cada expurgo gera um evento **sem dado pessoal** (categoria, quantidade, regra, data):
na carteira, no histórico local; no verificador, em ``eventos_expurgo``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import yaml

from ssi_poc4 import paths
from ssi_poc4.identity.wallet_store import Carteira

DIA = 86400
PADRAO = {
    "recibo_consentimento_pos_expiracao": 365,
    "historico_acessos": 365,
    "dados_no_verificador_apos_fim_do_consentimento": 0,
}


def carregar_prazos() -> dict[str, int]:
    """Prazos (dias) de ``config/retencao.yaml``, com os padrões da política."""
    try:
        config = yaml.safe_load(paths.config_file("retencao.yaml").read_text(encoding="utf-8"))
        prazos = {k: int(v) for k, v in (config.get("prazos_dias") or {}).items()}
    except (OSError, AttributeError, TypeError, ValueError):
        prazos = {}
    return {**PADRAO, **prazos}


def _ts(texto: Any) -> int | None:
    if isinstance(texto, (int, float)):
        return int(texto)
    if not texto:
        return None
    try:
        return int(datetime.fromisoformat(str(texto).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _evento(categoria: str, quantidade: int, regra: str, dias: int, agora: int) -> dict[str, Any]:
    return {
        "tipo": "expurgo",
        "categoria": categoria,
        "quantidade": quantidade,
        "regra": f"{regra}={dias}d",
        "data": _iso(agora),
    }


def expurgar_carteira(
    carteira: Carteira, agora: int, prazos: dict[str, int] | None = None
) -> list[dict[str, Any]]:
    """Apaga da carteira o que passou do prazo. Devolve os eventos de expurgo."""
    prazos = prazos or carregar_prazos()
    eventos = []

    dias = prazos["recibo_consentimento_pos_expiracao"]
    manter = []
    for item in carteira.consentimentos:
        recibo = item.get("recibo") or {}
        valido_ate = int(recibo.get("valido_ate", 0))
        revogado = item.get("status") == "revogado"
        if not revogado and valido_ate >= agora:
            manter.append(item)  # vigente
            continue
        fim = (_ts(item.get("revogado_em")) or valido_ate) if revogado else valido_ate
        if fim + dias * DIA < agora:
            continue  # passou do prazo: expurgar
        manter.append(item)
    removidos = len(carteira.consentimentos) - len(manter)
    carteira.consentimentos = manter
    if removidos:
        eventos.append(
            _evento(
                "recibos_consentimento",
                removidos,
                "recibo_consentimento_pos_expiracao",
                dias,
                agora,
            )
        )

    dias = prazos["historico_acessos"]
    limite = agora - dias * DIA
    acessos = [
        a for a in carteira.acessos if (_ts((a.get("evento") or {}).get("data")) or agora) >= limite
    ]
    if len(acessos) != len(carteira.acessos):
        eventos.append(
            _evento(
                "historico_acessos",
                len(carteira.acessos) - len(acessos),
                "historico_acessos",
                dias,
                agora,
            )
        )
        carteira.acessos = acessos
    historico = [h for h in carteira.historico if (_ts(h.get("data")) or agora) >= limite]
    if len(historico) != len(carteira.historico):
        eventos.append(
            _evento(
                "historico_local",
                len(carteira.historico) - len(historico),
                "historico_acessos",
                dias,
                agora,
            )
        )
        carteira.historico = historico

    carteira.historico.extend(eventos)
    return eventos


def expurgar_verificador(
    verificador: Any, agora: int | None = None, prazos: dict[str, int] | None = None
) -> list[dict[str, Any]]:
    """Apaga do verificador simulado os dados cujo consentimento acabou (prazo 0 = já)."""
    prazos = prazos or carregar_prazos()
    dias = prazos["dados_no_verificador_apos_fim_do_consentimento"]
    agora = verificador.agora() if agora is None else int(agora)
    consentimentos = verificador.infra.consentimentos
    contagem: dict[str, int] = {}
    manter = []
    for dado in verificador.dados_recebidos:
        if consentimentos.vigente(dado.recibo, verificador.did):
            manter.append(dado)
            continue
        estado = consentimentos.estado(dado.recibo)
        if estado.revogado:
            motivo, fim = "consentimento_revogado", estado.revogado_em
        elif agora > dado.valido_ate:
            motivo, fim = "consentimento_expirado", dado.valido_ate
        else:
            motivo, fim = "titular_desativado", agora
        if fim + dias * DIA <= agora:
            contagem[motivo] = contagem.get(motivo, 0) + 1
        else:
            manter.append(dado)
    verificador.dados_recebidos = manter
    eventos = [
        {
            **_evento(
                "dados_no_verificador",
                n,
                "dados_no_verificador_apos_fim_do_consentimento",
                dias,
                agora,
            ),
            "motivo": motivo,
        }
        for motivo, n in sorted(contagem.items())
    ]
    verificador.eventos_expurgo.extend(eventos)
    return eventos
