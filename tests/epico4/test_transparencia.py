"""US18 - Transparência e interoperabilidade.

Critérios:
- repositório público, com documentação e testes;
- credenciais no modelo W3C VC 2.0 e na regra de *disclosures* do SD-JWT; DIDs na
  sintaxe ``did:ethr``;
- a documentação declara o que **não** é padrão (registro de DID próprio, envelope e
  tipo de prova) e o caminho para SD-JWT VC;
- sem componentes proprietários ou serviços pagos obrigatórios.

(O repositório ser público é configuração do GitHub; aqui verifica-se o que o torna
auditável: licença aberta, documentação e testes no próprio repositório.)
"""

from __future__ import annotations

import base64
import hashlib
import json
import re

import yaml

from ssi_poc4 import paths
from ssi_poc4.credentials import sd

RAIZ = paths.project_root()
RE_DID_ETHR = re.compile(r"^did:ethr:(?:[a-zA-Z0-9_-]+:)?0x[0-9a-fA-F]{40}$")
LICENCAS_ABERTAS = ("GNU GENERAL PUBLIC LICENSE", "MIT License", "Apache License")
IMAGENS_ABERTAS = ("ghcr.io/foundry-rs/foundry", "ollama/ollama", "python:")


def _b64url_decode(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def test_documentacao_testes_e_licenca_aberta():
    for arquivo in ("README.md", "docs/arquitetura.md", "docs/historias-de-usuario.md"):
        assert (RAIZ / arquivo).is_file(), arquivo
    for epico in ("epico1", "epico2", "epico3", "epico4", "conformidade"):
        assert list((RAIZ / "tests" / epico).glob("test_*.py")), epico
    licenca = (RAIZ / "LICENSE").read_text(encoding="utf-8")
    assert any(nome in licenca for nome in LICENCAS_ABERTAS)
    pyproject = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")  # sem tomllib (3.10)
    assert re.search(r'^license = "[^"]+"', pyproject, re.M)
    assert re.search(r"^Repository = \"https://github.com/", pyproject, re.M)


def test_credencial_w3c_vc2_e_disclosures_sd_jwt(sessao, emitida):
    cred = emitida.credencial
    assert cred["@context"][0] == "https://www.w3.org/ns/credentials/v2"
    assert "VerifiableCredential" in cred["type"]
    assert {"issuer", "validFrom", "validUntil", "credentialSubject"} <= set(cred)
    assert cred["credentialSubject"]["id"] == sessao.carteira.did
    assert cred["_sd_alg"] == "sha-256"
    for disclosure in emitida.disclosures:
        sal, nome, _ = json.loads(_b64url_decode(disclosure))  # [salt, nome, valor]
        assert len(_b64url_decode(sal)) >= 16 and isinstance(nome, str)
        digest = base64.urlsafe_b64encode(hashlib.sha256(disclosure.encode()).digest())
        assert digest.decode().rstrip("=") in cred["_sd"] == sorted(cred["_sd"])
        assert sd.digest(disclosure) == digest.decode().rstrip("=")


def test_dids_na_sintaxe_did_ethr(sessao, banco, fintech):
    for did in (sessao.carteira.did, banco.did, fintech.did):
        assert RE_DID_ETHR.match(did), did


def test_documentacao_declara_o_que_nao_e_padrao():
    arquitetura = (RAIZ / "docs/arquitetura.md").read_text(encoding="utf-8")
    secao = arquitetura.split("## Interoperabilidade", 1)[1].split("\n## ", 1)[0]
    for elemento in ("Resolução do DID", "Envelope e prova"):
        linha = next(li for li in secao.splitlines() if li.startswith(f"| {elemento}"))
        assert linha.rstrip(" |").endswith("Não"), linha
    assert "SD-JWT VC" in secao and "PoC4Secp256k1Signature2026" in arquitetura
    readme = (RAIZ / "README.md").read_text(encoding="utf-8")
    assert "Interoperabilidade parcial" in readme and "SD-JWT VC" in readme


def test_sem_componentes_proprietarios_ou_pagos_obrigatorios():
    compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    imagens = [str(i) for i in compose.get("x-images", {}).values()]
    assert imagens and all(any(a in i for a in IMAGENS_ABERTAS) for i in imagens), imagens
    dockerfile = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.10-slim" in dockerfile
    # LLM e embeddings locais (Ollama) ou simulados; nenhuma chave de API exigida
    exemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"(OPENAI|ANTHROPIC|COHERE|GROQ|MISTRAL)_API_KEY", exemplo)
    from ssi_poc4.agent import llm

    assert set(llm.BACKENDS) == {"mock", "ollama"}


def test_prompt_do_agente_e_visivel_ao_titular(agente):
    """Transparência no uso de IA: a resposta traz exatamente o que o modelo recebeu."""
    r = agente.responder("Como revogo uma autorização?")
    papeis = [m["papel"] for m in r.prompt]
    assert papeis[0] == "system" and papeis[-1] in ("human", "tool")
    assert "NÃO toma decisão de crédito" in r.prompt[0]["conteudo"]
