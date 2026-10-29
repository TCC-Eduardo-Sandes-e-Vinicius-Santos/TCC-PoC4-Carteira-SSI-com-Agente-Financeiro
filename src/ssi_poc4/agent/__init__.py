"""Agente de IA local (Épico 4).

- ``pii_detector``: detecção determinística de PII (US13)
- ``token_vault``: tokenização e vault cifrado da sessão (US13)
- ``tools``: ``solicitar_atributo`` condicionada ao ConsentRegistry (US14)
- ``rag``: base de conhecimento pública no ChromaDB (US16)
- ``llm``, ``local``, ``simulado``: modelo local (Ollama) ou simulado, sem rede externa (US15)
- ``agente``: o fluxo de atendimento, sem decisão de crédito (US27)
"""
