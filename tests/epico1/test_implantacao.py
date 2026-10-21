"""Implantação do DIDRegistry: reaproveitamento entre reinícios (coerência carteira/cadeia).

Com um nó persistente (Anvil), o endereço implantado é salvo em
``$SSI_DATA_DIR/implantacoes.json`` e reaproveitado; DIDs, guardiões e rotações
continuam válidos depois de reiniciar a aplicação. Aqui o nó persistente é
simulado com o eth-tester tratado como RPC.
"""

from __future__ import annotations

import json

import pytest

from ssi_poc4 import paths
from ssi_poc4.chain import deploy
from ssi_poc4.chain.client import CadeiaIndisponivel, ClienteCadeia, conectar


class _ClienteRPC(ClienteCadeia):
    eh_eth_tester = False  # simula um nó persistente


@pytest.fixture
def cliente_rpc():
    return _ClienteRPC(conectar("eth-tester"))


def test_reaproveita_implantacao_salva(cliente_rpc, artefatos):
    primeiro = deploy.obter_did_registry(cliente_rpc, artefatos=artefatos)
    salvo = json.loads((paths.data_dir() / deploy.ARQUIVO_IMPLANTACOES).read_text())
    assert salvo[str(cliente_rpc.chain_id)]["DIDRegistry"] == primeiro.endereco

    segundo = deploy.obter_did_registry(cliente_rpc, artefatos=artefatos)
    assert segundo.endereco == primeiro.endereco


def test_reimplanta_se_o_endereco_salvo_nao_tem_codigo(cliente_rpc, artefatos):
    arquivo = paths.data_dir() / deploy.ARQUIVO_IMPLANTACOES
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    vazio = "0x000000000000000000000000000000000000dEaD"
    arquivo.write_text(json.dumps({str(cliente_rpc.chain_id): {"DIDRegistry": vazio}}))
    registro = deploy.obter_did_registry(cliente_rpc, artefatos=artefatos)
    assert registro.endereco != vazio


def test_endereco_fixo_por_variavel(monkeypatch, cliente_rpc, artefatos):
    implantado = deploy.obter_did_registry(cliente_rpc, artefatos=artefatos)
    monkeypatch.setenv("SSI_DID_REGISTRY_ADDRESS", implantado.endereco)
    assert (
        deploy.obter_did_registry(cliente_rpc, artefatos=artefatos).endereco == implantado.endereco
    )


def test_atrasos_configuraveis(monkeypatch, cliente, artefatos):
    monkeypatch.setenv("SSI_OWNER_DELAY", "120")
    monkeypatch.setenv("SSI_RECOVERY_DELAY", "60")
    registro = deploy.obter_did_registry(cliente, artefatos=artefatos)
    assert (registro.owner_delay, registro.recovery_delay) == (120, 60)


def test_backend_invalido():
    with pytest.raises(CadeiaIndisponivel):
        conectar("xpto")


def test_main_implanta(monkeypatch, capsys, artefatos):
    monkeypatch.setenv("SSI_CHAIN_BACKEND", "eth-tester")
    monkeypatch.setenv("SSI_CONTRACTS_ARTIFACTS", str(artefatos))
    assert deploy.main() == 0
    assert "DIDRegistry em 0x" in capsys.readouterr().out
