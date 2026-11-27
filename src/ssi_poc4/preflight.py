"""Verificação de ambiente antes de subir a interface (fail-fast).

Evita que o app suba "saudável" com a configuração inconsistente, por exemplo
``SSI_LLM_BACKEND=ollama`` sem o perfil ``ia`` do Compose, ou o modelo ainda não
baixado. Usa só a biblioteca padrão, para rodar antes de qualquer import pesado.

Uso::

    python -m ssi_poc4.preflight                      # só verifica
    python -m ssi_poc4.preflight -- streamlit run app/streamlit_app.py

Com ``--``, se tudo estiver certo, o processo é substituído pelo comando (exec),
que vira o PID 1 do container e recebe os sinais normalmente.

Variáveis lidas: ``SSI_CHAIN_BACKEND`` (rpc | eth-tester), ``CHAIN_RPC_URL``,
``SSI_LLM_BACKEND`` (ollama | mock), ``OLLAMA_HOST``, ``OLLAMA_MODEL``,
``OLLAMA_EMBED_MODEL`` e ``SSI_PREFLIGHT_TIMEOUT`` (segundos, padrão 60).
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ssi_poc4.agent.local import EndpointExterno, exigir_endpoint_local  # só biblioteca padrão

CHAIN_BACKENDS = {"rpc", "eth-tester"}
LLM_BACKENDS = {"ollama", "mock"}
# Famílias sem suporte a tool calling no Ollama (bind_tools falha com "does not support tools")
MODELOS_SEM_TOOLS = {"llama2", "llama3"}

DICA_PERFIL_IA = (
    "Suba com o perfil de IA: "
    "SSI_LLM_BACKEND=ollama docker compose --profile ia up -d  "
    "(ou use SSI_LLM_BACKEND=mock)."
)
DICA_PULL = "Baixe os modelos uma vez: docker compose --profile setup run --rm ollama-pull"


class PreflightError(RuntimeError):
    """Configuração inválida ou dependência indisponível."""


@dataclass
class Resultado:
    erros: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    ok: list[str] = field(default_factory=list)


def _http_json(url: str, body: dict | None = None, timeout: float = 3.0) -> object:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310 - URL vem da configuração local
        return json.loads(resp.read().decode())


def _aguardar(
    tentativa: Callable[[], object], timeout: float, intervalo: float = 1.0
) -> tuple[object | None, str]:
    """Repete ``tentativa`` até dar certo ou estourar ``timeout``."""
    fim = time.monotonic() + timeout
    ultimo_erro = ""
    while True:
        try:
            return tentativa(), ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            ultimo_erro = str(getattr(exc, "reason", exc))
        if time.monotonic() >= fim:
            return None, ultimo_erro
        time.sleep(intervalo)


def _nome_modelo(nome: str) -> str:
    return nome if ":" in nome else f"{nome}:latest"


def verificar_chain(env: Mapping[str, str], timeout: float, res: Resultado) -> None:
    backend = env.get("SSI_CHAIN_BACKEND", "rpc")
    if backend not in CHAIN_BACKENDS:
        res.erros.append(
            f"SSI_CHAIN_BACKEND={backend!r} inválido (use {' | '.join(sorted(CHAIN_BACKENDS))})."
        )
        return
    if backend == "eth-tester":
        res.ok.append("cadeia: eth-tester (em memória)")
        return
    url = env.get("CHAIN_RPC_URL", "http://localhost:8545")
    corpo = {"jsonrpc": "2.0", "id": 1, "method": "eth_chainId", "params": []}
    resposta, erro = _aguardar(lambda: _http_json(url, corpo), timeout)
    if not isinstance(resposta, dict) or "result" not in resposta:
        res.erros.append(
            f"Nó Ethereum indisponível em {url} ({erro or 'resposta inválida'}). "
            "Verifique o serviço 'chain' (docker compose ps)."
        )
        return
    res.ok.append(f"cadeia: {url} (chainId {int(resposta['result'], 16)})")


def verificar_llm(env: Mapping[str, str], timeout: float, res: Resultado) -> None:
    backend = env.get("SSI_LLM_BACKEND", "mock")
    host = env.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    if backend not in LLM_BACKENDS:
        res.erros.append(
            f"SSI_LLM_BACKEND={backend!r} inválido (use {' | '.join(sorted(LLM_BACKENDS))})."
        )
        return
    if backend == "mock":
        # Perfil 'ia' ligado com backend mock: não é erro, mas provavelmente engano.
        tags, _ = _aguardar(lambda: _http_json(f"{host}/api/tags", timeout=1.0), 0)
        if tags is not None:
            res.avisos.append(
                f"Ollama respondeu em {host}, mas SSI_LLM_BACKEND=mock: o LLM real NÃO "
                "será usado. Defina SSI_LLM_BACKEND=ollama."
            )
        res.ok.append("LLM: mock")
        return

    modelo = env.get("OLLAMA_MODEL", "llama3.1:8b")
    if modelo.split(":", 1)[0] in MODELOS_SEM_TOOLS:
        res.erros.append(
            f"OLLAMA_MODEL={modelo} não suporta tool calling no Ollama, e o agente usa a "
            "ferramenta solicitar_atributo. Use OLLAMA_MODEL=llama3.1:8b (ou qwen2.5:7b)."
        )
        return

    try:
        exigir_endpoint_local(host)  # US15: nada de LLM fora desta máquina/rede local
    except EndpointExterno as exc:
        res.erros.append(str(exc))
        return

    tags, erro = _aguardar(lambda: _http_json(f"{host}/api/tags"), timeout)
    if not isinstance(tags, dict):
        res.erros.append(
            f"SSI_LLM_BACKEND=ollama, mas o Ollama não responde em {host} ({erro}). "
            + DICA_PERFIL_IA
        )
        return
    disponiveis = {_nome_modelo(m.get("name", "")) for m in tags.get("models", [])}
    faltando = [
        m
        for m in (env.get("OLLAMA_MODEL", "llama3.1:8b"), env.get("OLLAMA_EMBED_MODEL"))
        if m and _nome_modelo(m) not in disponiveis
    ]
    if faltando:
        res.erros.append(f"Modelo(s) ausente(s) no Ollama: {', '.join(faltando)}. " + DICA_PULL)
        return
    res.ok.append(f"LLM: ollama em {host} ({env.get('OLLAMA_MODEL', 'llama3.1:8b')})")


def verificar(env: Mapping[str, str] | None = None) -> Resultado:
    env = os.environ if env is None else env
    try:
        timeout = float(env.get("SSI_PREFLIGHT_TIMEOUT", "60"))
    except ValueError as exc:
        raise PreflightError("SSI_PREFLIGHT_TIMEOUT deve ser um número de segundos.") from exc
    res = Resultado()
    verificar_chain(env, timeout, res)
    verificar_llm(env, timeout, res)
    return res


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    comando: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        comando, argv = argv[i + 1 :], argv[:i]
    if argv:
        print(__doc__)
        return 0 if argv[0] in {"-h", "--help"} else 2

    try:
        res = verificar()
    except PreflightError as exc:
        print(f"[preflight] ERRO: {exc}", file=sys.stderr)
        return 1
    for linha in res.ok:
        print(f"[preflight] ok: {linha}")
    for linha in res.avisos:
        print(f"[preflight] AVISO: {linha}", file=sys.stderr)
    if res.erros:
        for linha in res.erros:
            print(f"[preflight] ERRO: {linha}", file=sys.stderr)
        return 1
    if comando:
        sys.stdout.flush()
        os.execvp(comando[0], comando)  # nosec B606 - comando fixo do Dockerfile
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
