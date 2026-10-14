"""PoC4: Carteira SSI com Agente Financeiro.

Subpacotes (um por domínio, ver docs/arquitetura.md):

- ``identity``: chaves secp256k1, DID ``did:ethr`` e carteira cifrada (Épico 1)
- ``chain``: cliente web3.py e implantação dos contratos (Épicos 1 a 3)
- ``credentials``: emissão, divulgação seletiva e verificação (Épico 2)
- ``consent``: recibos de consentimento e auditoria (Épico 3)
- ``privacy``: eliminação, retenção/expurgo e exportação (PPSI)
- ``incident``: contenção e registro de incidentes, em simulação (PPSI)
- ``agent``: detecção de PII, tokenização, RAG e ferramentas do agente (Épico 4)
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ssi-poc4")
except PackageNotFoundError:  # executado a partir do código-fonte, sem instalação
    __version__ = "0.0.0"

__all__ = ["__version__"]
