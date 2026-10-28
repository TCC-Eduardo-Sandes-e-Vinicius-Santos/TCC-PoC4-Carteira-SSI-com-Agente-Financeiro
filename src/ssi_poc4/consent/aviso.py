"""Aviso de privacidade versionado (US23, PPSI 25.1 e 25.6).

O texto é ``docs/conformidade/aviso-de-privacidade.md``; a versão vem da linha
``**Versão:** X.Y`` do próprio arquivo. A carteira guarda a versão aceita e a data;
sem aceite da versão atual não se emite recibo de consentimento, e uma versão nova
exige novo aceite. Cada recibo registra a versão aceita (``notice_version``).
"""

from __future__ import annotations

import re
from pathlib import Path

from ssi_poc4 import paths
from ssi_poc4.identity.wallet_store import Carteira, agora_utc

ARQUIVO = "aviso-de-privacidade.md"
_RE_VERSAO = re.compile(r"\*\*Vers[aã]o:\*\*\s*([0-9][0-9A-Za-z.\-]*)")


class AvisoNaoAceito(PermissionError):
    """O titular ainda não aceitou a versão vigente do aviso de privacidade."""


def caminho() -> Path:
    return paths.conformidade_doc(ARQUIVO)


def texto() -> str:
    return caminho().read_text(encoding="utf-8")


def versao_atual() -> str:
    m = _RE_VERSAO.search(texto())
    if not m:
        raise ValueError(f"{ARQUIVO} sem a linha '**Versão:** X.Y'.")
    return m.group(1)


def aceite_vigente(carteira: Carteira) -> bool:
    aceito = carteira.aviso_aceito or {}
    return aceito.get("versao") == versao_atual()


def aceitar(carteira: Carteira) -> str:
    """Registra o aceite da versão atual na carteira. Devolve a versão aceita."""
    versao = versao_atual()
    carteira.aviso_aceito = {"versao": versao, "aceito_em": agora_utc()}
    carteira.registrar_evento("aviso_aceito", versao=versao)
    return versao


def exigir_aceite(carteira: Carteira) -> str:
    """Versão aceita, ou :class:`AvisoNaoAceito` se faltar o aceite da versão atual."""
    if not aceite_vigente(carteira):
        raise AvisoNaoAceito(
            f"Leia e aceite o aviso de privacidade (versão {versao_atual()}) antes de consentir."
        )
    return carteira.aviso_aceito["versao"]
