"""Compilação dos contratos no build: sem .sol, o build não pode quebrar."""

import json

import pytest

from ..src.ssi_poc4.chain import compile as compilar


def test_sem_contratos_grava_manifesto_vazio(tmp_path):
    src, out = tmp_path / "contracts", tmp_path / "build"
    src.mkdir()
    assert compilar.compile_contracts(src, out) == []
    manifesto = json.loads((out / "manifest.json").read_text())
    assert manifesto["contracts"] == [] and manifesto["evm_version"] == "paris"


def test_main_sem_pasta_de_contratos(tmp_path):
    assert compilar.main(["--src", str(tmp_path / "nao-existe"), "--out", str(tmp_path)]) == 0


def test_load_artifact(tmp_path):
    (tmp_path / "X.json").write_text(json.dumps({"abi": [], "bytecode": "0x00"}))
    assert compilar.load_artifact("X", tmp_path)["bytecode"] == "0x00"
    with pytest.raises(FileNotFoundError, match="ssi_poc4.chain.compile"):
        compilar.load_artifact("Y", tmp_path)


def test_artifacts_dir_respeita_variavel(monkeypatch, tmp_path):
    from ssi_poc4 import paths

    monkeypatch.setenv("SSI_CONTRACTS_ARTIFACTS", str(tmp_path))
    assert paths.artifacts_dir() == tmp_path.resolve()
