"""Compila os contratos Solidity e grava ABI + bytecode em JSON.

Uso (o Dockerfile roda isto no estágio builder)::

    python -m ssi_poc4.chain.compile                      # contracts/ -> build/contracts/
    python -m ssi_poc4.chain.compile --src contracts --out /opt/contracts-build

Para cada contrato gera ``<Nome>.json`` com ``abi``, ``bytecode``, ``source`` e a
versão do compilador, e um ``manifest.json`` com a lista. Assim o runtime carrega
os artefatos (``load_artifact``) sem precisar do solc. Sem nenhum ``.sol`` (fase
anterior ao Épico 1), grava um manifesto vazio e termina com sucesso.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from ssi_poc4 import paths

MANIFEST = "manifest.json"
DEFAULT_SOLC = "0.8.24"
# 'paris' evita o opcode PUSH0 (ver docs/arquitetura.md, Dependências Externas)
DEFAULT_EVM = "paris"


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def compile_contracts(
    src: Path,
    out: Path,
    solc_version: str = DEFAULT_SOLC,
    evm_version: str = DEFAULT_EVM,
) -> list[str]:
    """Compila ``src/*.sol`` para ``out``. Devolve os nomes dos contratos gerados."""
    out.mkdir(parents=True, exist_ok=True)
    sources = sorted(src.glob("*.sol")) if src.is_dir() else []
    manifest: dict[str, Any] = {"solc": solc_version, "evm_version": evm_version, "contracts": []}

    if not sources:
        _write_json(out / MANIFEST, manifest)
        return []

    import solcx  # import tardio: só o builder/dev precisam do compilador

    compiled = solcx.compile_files(
        [str(s) for s in sources],
        output_values=["abi", "bin"],
        solc_version=solc_version,
        evm_version=evm_version,
        optimize=True,
        allow_paths=[str(src.resolve())],
    )
    names: list[str] = []
    for key, data in sorted(compiled.items()):
        source, name = key.rsplit(":", 1)
        if not data.get("bin"):  # interfaces e contratos abstratos
            continue
        _write_json(
            out / f"{name}.json",
            {
                "contractName": name,
                "source": Path(source).name,
                "abi": data["abi"],
                "bytecode": "0x" + data["bin"],
                "solc": solc_version,
                "evm_version": evm_version,
            },
        )
        names.append(name)
    manifest["contracts"] = names
    _write_json(out / MANIFEST, manifest)
    return names


def load_artifact(name: str, directory: Path | None = None) -> dict[str, Any]:
    """Carrega ``<name>.json`` gerado por :func:`compile_contracts`."""
    path = (directory or paths.artifacts_dir()) / f"{name}.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"Artefato do contrato '{name}' não encontrado em {path}. "
            "Rode: python -m ssi_poc4.chain.compile"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--src", type=Path, default=paths.contracts_dir())
    parser.add_argument("--out", type=Path, default=paths.artifacts_dir())
    parser.add_argument("--solc", default=os.environ.get("SOLC_VERSION", DEFAULT_SOLC))
    parser.add_argument("--evm-version", default=DEFAULT_EVM)
    args = parser.parse_args(argv)

    names = compile_contracts(args.src, args.out, args.solc, args.evm_version)
    if names:
        print(f"{len(names)} contrato(s) compilado(s) em {args.out}: {', '.join(names)}")
    else:
        print(f"Nenhum .sol em {args.src}; manifesto vazio gravado em {args.out}.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
