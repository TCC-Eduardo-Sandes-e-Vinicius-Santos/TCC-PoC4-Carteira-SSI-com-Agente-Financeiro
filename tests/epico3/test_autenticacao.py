"""US12 - Autenticação multifator da carteira.

Critérios:
- abrir a carteira exige senha e TOTP válidos;
- TOTP incorreto ou expirado é rejeitado;
- política mínima de senha na criação e scrypt com parâmetros de produção (marca ``slow``,
  em ``tests/epico1/test_controle.py::test_scrypt_com_parametros_de_producao``);
- a documentação declara que o TOTP é controle de interface e não protege o arquivo.
"""

from __future__ import annotations

import time

import pyotp
import pytest

from ssi_poc4 import paths
from ssi_poc4.identity import mfa
from ssi_poc4.identity.mfa import SenhaFraca
from ssi_poc4.identity.wallet_store import SenhaIncorreta, SessaoCarteira, TOTPInvalido


def test_abre_so_com_senha_e_totp(sessao, senha, totp):
    with pytest.raises(TOTPInvalido):
        SessaoCarteira.abrir(senha, "", sessao.caminho)
    with pytest.raises(SenhaIncorreta):
        SessaoCarteira.abrir("Senha-Errada#2026", totp(sessao), sessao.caminho)
    assert SessaoCarteira.abrir(senha, totp(sessao), sessao.caminho).carteira.did


def test_totp_expirado_e_rejeitado(sessao, senha):
    segredo = sessao.carteira.segredo_totp
    gerador = pyotp.TOTP(segredo)
    agora = time.time()
    antigo = gerador.at(agora - 5 * 30)  # 5 janelas atrás (2,5 min): expirado
    if gerador.verify(antigo, valid_window=1):  # colisão (1 em 10^6)
        pytest.skip("código antigo coincide com um vigente")
    assert not mfa.verificar_codigo(segredo, antigo)
    with pytest.raises(TOTPInvalido):
        SessaoCarteira.abrir(senha, antigo, sessao.caminho)


def test_tolerancia_de_uma_janela(sessao, senha):
    """Defasagem de relógio de até 30 s é aceita (janela anterior)."""
    gerador = pyotp.TOTP(sessao.carteira.segredo_totp)
    anterior = gerador.at(time.time() - 30)
    assert SessaoCarteira.abrir(senha, anterior, sessao.caminho).carteira.did


def test_politica_de_senha_na_criacao(tmp_path):
    with pytest.raises(SenhaFraca):
        SessaoCarteira.criar("curta", tmp_path / "c.enc.json")


def test_documentacao_declara_o_limite_do_totp():
    readme = (paths.project_root() / "README.md").read_text(encoding="utf-8")
    assert "TOTP não protege o arquivo" in readme
    doc = " ".join(mfa.__doc__.replace("*", "").split())
    assert "controle de interface" in doc
