"""Garantias de processamento local da IA (US15). Só biblioteca padrão.

- :func:`exigir_endpoint_local`: o endereço do Ollama tem de ser desta máquina ou da
  rede local (loopback, faixas privadas, nome de serviço do Docker sem ponto ou
  sufixos ``.local``/``.lan``/``.internal``). Um nome público é recusado, para que um
  ``OLLAMA_HOST`` mal configurado não envie o texto do titular a um serviço externo.
- :func:`desativar_telemetria`: desliga o *tracing* do LangChain/LangSmith e a
  telemetria do ChromaDB no processo, mesmo que o ambiente tenha ligado.

O módulo é usado também por :mod:`ssi_poc4.preflight`, que roda antes de qualquer
import pesado.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlsplit

SUFIXOS_LOCAIS = (".local", ".lan", ".internal", ".home.arpa", ".localhost")

# Variáveis que, se ligadas, fariam bibliotecas enviarem dados para fora.
TELEMETRIA_DESLIGADA = {
    "LANGCHAIN_TRACING_V2": "false",
    "LANGCHAIN_TRACING": "false",
    "LANGSMITH_TRACING": "false",
    "LANGSMITH_TRACING_V2": "false",
    "ANONYMIZED_TELEMETRY": "False",
}


class EndpointExterno(ValueError):
    """O endpoint de IA configurado não é local: o envio seria a um terceiro."""


def _ip_local(ip: str) -> bool:
    try:
        endereco = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    return endereco.is_loopback or endereco.is_private or endereco.is_link_local


def host_local(host: str, resolver: bool = True) -> bool:
    host = (host or "").strip("[]").lower().rstrip(".")
    if not host:
        return False
    if _ip_local(host):
        return True
    try:
        ipaddress.ip_address(host)
        return False  # IP literal público
    except ValueError:
        pass
    if host == "localhost" or "." not in host or host.endswith(SUFIXOS_LOCAIS):
        return True
    if not resolver:
        return False
    try:
        enderecos = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    return bool(enderecos) and all(_ip_local(ip) for ip in enderecos)


def exigir_endpoint_local(url: str, resolver: bool = True) -> str:
    """Devolve ``url`` se apontar para esta máquina ou a rede local; senão, erro."""
    partes = urlsplit(url if "://" in url else f"http://{url}")
    if partes.scheme not in ("http", "https"):
        raise EndpointExterno(f"Esquema não suportado para o LLM local: {partes.scheme!r}.")
    if not host_local(partes.hostname or "", resolver=resolver):
        raise EndpointExterno(
            f"O endpoint {partes.hostname!r} não é local. O agente só usa o Ollama desta "
            "máquina ou da rede local (US15); ajuste OLLAMA_HOST."
        )
    return url


def desativar_telemetria(ambiente: dict[str, str] | None = None) -> None:
    alvo = os.environ if ambiente is None else ambiente
    alvo.update(TELEMETRIA_DESLIGADA)
