"""Teste de fumaça do empacotamento: o pacote ssi_poc4 está instalado e completo.

Garante que ``pip install -e .`` (ou a instalação na imagem Docker) expõe todos
os subpacotes previstos na arquitetura e que os recursos fora do pacote são
localizados. Falha cedo se o layout src/ for quebrado.
"""

import importlib
from importlib.metadata import version

import pytest

import ssi_poc4
from ..src.ssi_poc4 import paths

SUBPACOTES = [
    "identity",
    "chain",
    "credentials",
    "consent",
    "privacy",
    "incident",
    "agent",
]


def test_pacote_instalado_com_metadados():
    assert ssi_poc4.__version__ == version("ssi-poc4")


@pytest.mark.parametrize("nome", SUBPACOTES)
def test_subpacote_importavel(nome):
    importlib.import_module(f"ssi_poc4.{nome}")


def test_recursos_fora_do_pacote_sao_localizados():
    assert paths.config_file("retencao.yaml").is_file()
    assert paths.conformidade_doc("registro-de-operacoes.yaml").is_file()
    assert paths.conformidade_doc("aviso-de-privacidade.md").is_file()


def test_raiz_respeita_variavel_de_ambiente(monkeypatch, tmp_path):
    monkeypatch.setenv("SSI_PROJECT_ROOT", str(tmp_path))
    assert paths.project_root() == tmp_path.resolve()
    assert paths.contracts_dir() == tmp_path.resolve() / "contracts"


def test_data_dir_respeita_variavel_de_ambiente(monkeypatch, tmp_path):
    monkeypatch.setenv("SSI_DATA_DIR", str(tmp_path / "dados"))
    assert paths.data_dir() == (tmp_path / "dados").resolve()
