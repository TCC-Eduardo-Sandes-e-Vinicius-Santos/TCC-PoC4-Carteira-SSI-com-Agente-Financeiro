# Arquitetura Técnica

## Introdução

<div align="justify">&emsp;&emsp;
Este documento descreve o funcionamento interno da PoC: os módulos que a compõem, como se comunicam, o fluxo desde a criação da identidade pelo titular até a verificação de uma credencial por um terceiro, e as decisões de design de segurança e privacidade adotadas, em especial: (i) o uso de blockchain apenas como âncora de confiança, sem armazenar dado pessoal; (ii) a divulgação seletiva por hash com sal; e (iii) a atuação de um agente de IA local que nunca recebe dados pessoais em claro. A finalidade do tratamento é viabilizar a verificação de identidade financeira (KYC) com controle do titular sobre seus dados. A implementação não compartilha dados com terceiros nem realiza transferência internacional.
</div>

> **Status:** documento de projeto. Trechos de contrato e esquemas são o desenho-alvo e serão atualizados conforme os épicos (Épico 1 a Épico 4, ver `README.md`) forem implementados e testados.

---

## Visão Geral dos Componentes

```text
┌──────────────────────────────────────────────────────────────────────────┐
│                      Streamlit (app/streamlit_app.py)                    │
│     Aba Banco (emissor)    Aba Carteira (titular)    Aba Fintech         │
└───────┬─────────────────────────┬─────────────────────────┬──────────────┘
        │                         │                         │
┌───────▼────────┐       ┌────────▼───────────────┐   ┌─────▼───────────┐
│ credentials/   │       │ identity/  consent/    │   │ credentials/    │
│ issuer.py      │       │ keys, did, wallet_store│   │ verifier.py     │
└───────┬────────┘       │ holder.py, recibos     │   └─────┬───────────┘
        │                └───┬─────────────┬──────┘         │
        │                    │             │                │
        │                    │      ┌──────▼──────────────┐ │
        │                    │      │ agent/              │ │
        │                    │      │ pii_detector        │ │
        │                    │      │ token_vault (AES)   │ │
        │                    │      │ rag (ChromaDB)      │ │
        │                    │      │ tools (consentimento)│ │
        │                    │      └──────┬──────────────┘ │
        │                    │             │ HTTP local     │
        │                    │      ┌──────▼──────────────┐ │
        │                    │      │ Ollama (llama3:8b)  │ │
        │                    │      │ localhost:11434     │ │
        │                    │      └─────────────────────┘ │
        ▼                    ▼                              ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                  chain/client.py (web3.py) → Nó Ethereum local           │
│  DIDRegistry  IssuerRegistry  CredentialStatus  ConsentRegistry AuditLog │
│               (somente DIDs, hashes e status: nenhum dado pessoal)       │
└──────────────────────────────────────────────────────────────────────────┘
```

**Por que essa separação?** Cada ator opera com as próprias chaves e só enxerga o que lhe cabe: o banco emite, mas não vê o que o titular revela depois; a fintech só recebe os atributos consentidos; o agente de IA só recebe texto tokenizado. A cadeia atua como registro público de confiança (quem é emissor, o que foi revogado, o que foi consentido), e jamais como repositório de dados.

---

## Módulos

### `identity/` - Chaves, DID e Carteira

- `keys.py`: gera o par de chaves **secp256k1** localmente com `eth-account`.
- `did.py`: deriva o DID `did:ethr:0x<endereço>` a partir da chave pública. Como no ERC-1056, **o DID existe sem nenhuma transação**: o dono padrão é o próprio endereço. Isso atende **Existência** (*Gerar DID Local*, *Autoemitir Identidade*).
- `wallet_store.py`: guarda chave privada, *disclosures* das credenciais e o *vault* de tokens em arquivo local cifrado com **AES-256-GCM**, com chave derivada da senha por **scrypt**. Atende **Controle** (*Armazenar Dados Localmente*, *Acessar via Chaves Privadas*) e **Portabilidade** (exportação e importação do arquivo cifrado).
- **Autenticação multifator:** abertura da carteira com senha + TOTP (`pyotp`) (*Autenticar por Multifator*).

### `chain/` - Cliente Ethereum

- `client.py`: encapsula `web3.py`; expõe funções de alto nível (rotacionar chave, registrar consentimento, consultar revogação).
- `deploy.py`: compila (`py-solc-x`) e implanta os contratos. Nos testes usa-se `eth-tester`; na demonstração, um nó Anvil via Docker.

### Contratos Solidity

| Contrato           | Guarda                                                                                 | Épico |
| ------------------ | -------------------------------------------------------------------------------------- | ----- |
| `DIDRegistry`      | Dono atual do DID, versão, guardiões, limiar de recuperação, estado (ativo/desativado) | 1     |
| `IssuerRegistry`   | Endereços de emissores confiáveis                                                      | 2     |
| `CredentialStatus` | Hash da credencial e flag de revogação                                                 | 2     |
| `ConsentRegistry`  | Hash do recibo de consentimento, validade e revogação                                  | 3     |
| `AuditLog`         | Hash de eventos de acesso                                                              | 3     |

**Decisões relevantes do `DIDRegistry`:**

- Rotação de dono (`changeOwner`) e desativação (`deactivate`) apenas pelo dono atual.
- **Recuperação social:** o titular define guardiões e um limiar; quando o número de votos distintos para o mesmo novo dono atinge o limiar, o dono é trocado. Cada mudança incrementa uma `version`, o que invalida votos pendentes. Isso responde à limitação de perda de chave que o artigo de van Bokkem et al. aponta para soluções em blockchain.
- A lista de guardiões é pública (endereços pseudônimos), o que é registrado como limitação.
- **Melhorias previstas:** *timelock* na recuperação e impedimento de o dono ser guardião de si mesmo.

### `credentials/` - Credencial Verificável com Divulgação Seletiva

Formato inspirado no W3C Verifiable Credentials com divulgação seletiva no estilo SD-JWT.

```json
{
  "@context": ["https://www.w3.org/2018/credentials/v1"],
  "type": ["VerifiableCredential", "KYCFinanceiroCredential"],
  "id": "urn:uuid:7c1e...",
  "issuer": "did:ethr:0xBANCO...",
  "holder": "did:ethr:0xTITULAR...",
  "issuanceDate": "2026-10-11T12:00:00Z",
  "expirationDate": "2027-10-11T12:00:00Z",
  "claimHashes": ["0x9f..", "0x1a..", "0xc4.."],
  "proof": {
    "type": "EcdsaSecp256k1Signature",
    "verificationMethod": "did:ethr:0xBANCO...#owner",
    "signature": "0x..."
  }
}
```

- **Hash do claim:** `sha256(salt || nome || valor_canonico)`, com salt aleatório de 16 bytes por atributo. A lista de hashes é ordenada, para não revelar a ordem dos atributos.
- **Disclosures:** `{salt, nome, valor}` entregues apenas ao titular e guardadas na carteira.
- **Assinatura:** o emissor assina o hash da credencial canonicalizada com secp256k1.
- **Âncora on-chain:** apenas o hash da credencial, em `CredentialStatus`, para revogação.

| Claim                 | Tipo                                           | Observação                                                                                                                         |
| --------------------- | ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `nome_completo`       | string                                         |                                                                                                                                    |
| `cpf`                 | string                                         | CPF válido gerado com Faker                                                                                                        |
| `data_nascimento`     | data                                           | Raramente revelada                                                                                                                 |
| `maior_de_18`         | bool (predicado)                               | Substitui a data de nascimento                                                                                                     |
| `renda_faixa`         | enum (`ate_3k`, `3k_5k`, `5k_10k`, `10k_mais`) | Divulgação por faixa, sem ZKP                                                                                                      |
| `restricao_cadastral` | bool                                           |                                                                                                                                    |
| `score_faixa`         | enum                                           | Dado financeiro de risco elevado (perfilagem) usado no Épico 4. **Não é dado pessoal sensível** no sentido do art. 5º, II, da LGPD |

**Apresentação:** a carteira envia à fintech a credencial assinada, as *disclosures* dos atributos consentidos e uma assinatura do titular sobre o *challenge* (nonce) da sessão, o que vincula a apresentação ao titular e dificulta *replay*.

**Verificação (`verifier.py`):**
1. A assinatura do emissor é válida.
2. O emissor consta no `IssuerRegistry`.
3. A credencial não expirou nem foi revogada.
4. O hash de cada *disclosure* recebida está em `claimHashes`.
5. Há consentimento vigente em `ConsentRegistry` para aquela finalidade.
6. A assinatura do titular sobre o *challenge* é válida e o DID do titular está ativo.

### `consent/` - Consentimento e Auditoria

- **Recibo de consentimento:** JSON com DID do titular, DID do verificador, atributos, finalidade, validade e nonce, assinado com a chave do titular. Apenas o hash vai ao `ConsentRegistry` (*Assinar Permissões*).
- **Revogação:** o titular registra a revogação na cadeia; o verificador e o agente passam a negar acesso.
- **Auditoria:** cada acesso a atributo gera um evento cujo hash é gravado no `AuditLog`; o detalhe fica no histórico local da carteira, exibido ao titular (**Acesso**).

### `agent/` - Agente de IA Local

Implementa *Minimizar com Agente de IA*, *Atribuir Token* e *Fazer Filtragem Local*.

1. **`pii_detector.py`:** detecta CPF e CNPJ (com validação de dígito verificador), telefone, e-mail e chave Pix por regras, com *recognizers* customizados. Opcionalmente complementado por LLM para PII contextual. Diferente da PoC3, o detector determinístico é a primeira camada para reduzir falsos negativos.
2. **`token_vault.py`:** substitui cada PII por um token (`<CPF_1>`) e guarda o mapeamento em *vault* cifrado com AES-GCM, local ao titular. A detokenização ocorre apenas na saída, dentro da carteira.
3. **`rag.py`:** ChromaDB com documentos públicos (produtos, política de crédito, FAQ). Nenhum dado do cliente é indexado.
4. **`tools.py`:** `solicitar_atributo(nome, finalidade)` consulta o `ConsentRegistry` e só então libera o atributo, ainda assim em forma tokenizada ou faixa. Sem consentimento vigente, retorna negação.
5. **Inferência:** `llama3:8b` via Ollama em `localhost:11434` (LangChain), com `temperature` baixa. Nenhuma chamada a API externa.

**Fluxo de uma mensagem:** texto do titular → `pii_detector` → `token_vault` → prompt tokenizado + contexto RAG → LLM → eventual chamada de ferramenta (checa consentimento) → resposta → detokenização local → exibição.

---

## Privacidade por Design e Conformidade (PPSI 2.0)

Para que o índice iPriv resulte do projeto, a arquitetura inclui mecanismos que atendem diretamente medidas do PPSI 2.0. As metas e evidências estão em `docs/conformidade/ppsi-priorizacao.md`.

| Mecanismo                                                                    | Módulo                                            | Medidas          | Histórias  |
| ---------------------------------------------------------------------------- | ------------------------------------------------- | ---------------- | ---------- |
| Eliminação da identidade com comprovante sem dado pessoal                    | `privacy/deletion.py`                             | 23.7             | US20       |
| Retenção configurável e expurgo automático (carteira e verificador)          | `privacy/retention.py`, `config/retencao.yaml`    | 23.7             | US25       |
| Retificação por reemissão: validação, nova credencial, revogação da anterior | `credentials/issuer.py`, `CredentialStatus`       | 25.5             | US21       |
| Recusa de emissão a menores de 18                                            | `credentials/issuer.py`                           | 23.5             | US22       |
| Aviso de privacidade versionado, registrado no recibo (`notice_version`)     | `consent/`, interface                             | 25.1, 25.6       | US23       |
| "Meus dados": forma e duração do tratamento; exportação completa             | `privacy/export.py`, interface                    | 25.4             | US24       |
| Contenção, registro e comunicação de incidentes (simulação)                  | `incident/`                                       | 20.1, 25.8       | US26       |
| Emissor descarta os sais após a entrega; hashes com sal na auditoria         | `credentials/issuer.py`, `consent/`               | 23.6             | US06, US11 |
| Auditoria da detecção de PII por formato; agente sem decisão de crédito      | `agent/`, *notebook*                              | 25.9             | US27       |
| CI: testes, consistência do registro de operações, `pip-audit`, `bandit`     | `.github/workflows/ci.yml`, `tests/conformidade/` | 19.2, 19.4, 25.7 | US28       |

**Dois pontos de projeto a observar:**
1. O recibo de consentimento passa a incluir `notice_version`, ligando cada autorização à versão do aviso aceito.
2. A anonimização plena (23.6) não é atingível numa SSI, pois o DID é um identificador persistente. O projeto mitiga a correlação, mas declara o limite.

---

## Mapeamento no SIG

| Softgoal / operacionalização                                                                  | Onde aparece                                                 |
| --------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| Minimizar com Agente de IA                                                                    | `agent/tools.py` condicionado ao consentimento               |
| Atribuir Token                                                                                | `agent/token_vault.py`                                       |
| Fazer Filtragem Local / Coleta Seletiva                                                       | `pii_detector` antes do prompt; pedidos por finalidade       |
| Aplicar AES                                                                                   | AES-GCM na carteira e no *vault*                             |
| Aplicar ECC                                                                                   | secp256k1 em chaves e assinaturas                            |
| Autenticar por Multifator                                                                     | Senha + TOTP                                                 |
| Implementar RBAC                                                                              | Papéis titular, emissor e verificador                        |
| Auditoria                                                                                     | `AuditLog` on-chain + histórico local                        |
| Fazer Backup / Replicar Dados                                                                 | Exportação cifrada da carteira; estado replicado pela cadeia |
| Gerar DID Local / Autoemitir Identidade / Implementar DIDs                                    | `identity/did.py`, `DIDRegistry`                             |
| Armazenar Dados Localmente / Acessar via Chaves Privadas                                      | `wallet_store.py`                                            |
| Assinar Permissões                                                                            | Recibo de consentimento                                      |
| Implementar Mecanismo de Verificação                                                          | `verifier.py`                                                |
| Exportar Identidade Estruturada                                                               | Credencial no formato W3C VC                                 |
| Abrir Código-Fonte / Explicar Funcionamento / Ser Gratuito / Possuir Arquitetura Independente | Repositório público e esta documentação                      |

Fora do escopo desta PoC (nós OR do SIG): k-anonimato, l-diversidade, t-proximidade e perturbação (cobertos na PoC1); TLS (a demonstração roda em ambiente local, ver Limitações); criptografia assimétrica de dados e homomórfica.

---

## Modelo de Ameaças (resumo)

| Ameaça                               | Mitigação atual                                                 | Limitação conhecida                                                              |
| ------------------------------------ | --------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Perda da chave privada do titular    | Recuperação social por guardiões; exportação cifrada            | Guardiões são públicos e pseudônimos; sem *timelock* na versão inicial           |
| Dado pessoal exposto na cadeia       | Apenas DIDs, hashes e status; teste varre eventos e *storage*   | Hashes ligados a um DID são pseudonimização, não anonimização                    |
| Correlação entre apresentações       | Divulgação seletiva e *challenge* por sessão                    | O DID é um identificador estável; não há DID por relação                         |
| *Replay* de apresentação             | *Challenge* assinado pelo titular                               | Depende de o verificador gerar nonces únicos                                     |
| Emissor malicioso ou comprometido    | `IssuerRegistry` e revogação                                    | A confiança no emissor continua centralizada (Provabilidade parcial)             |
| Atributos além do que foi consentido | Verificação de consentimento on-chain e na ferramenta do agente | Verificador pode reter o que recebeu; fora do controle técnico                   |
| Vazamento de PII ao LLM              | Detecção + tokenização antes do prompt                          | Falsos negativos da detecção; injeção de prompt pode tentar induzir a ferramenta |
| Roubo do arquivo da carteira         | AES-256-GCM, scrypt e TOTP                                      | Senha fraca reduz a proteção                                                     |
| Comunicação sem TLS na demonstração  | Ambiente local isolado                                          | Em produção, TLS é obrigatório                                                   |

---

## Dependências Externas

| Componente                                | Papel                                                           | Observação                                                   |
| ----------------------------------------- | --------------------------------------------------------------- | ------------------------------------------------------------ |
| **Ethereum local** (`eth-tester` / Anvil) | Ledger de DIDs, emissores, revogação, consentimento e auditoria | `eth-tester` nos testes, Anvil via Docker na demonstração    |
| **web3.py**, **py-solc-x**                | Interação com a cadeia e compilação dos contratos               | Se houver erro de opcode, compilar com `evm_version="paris"` |
| **eth-account**, **cryptography**         | Chaves secp256k1, assinaturas, AES-GCM, scrypt                  |                                                              |
| **pyotp**                                 | TOTP para MFA                                                   |                                                              |
| **Ollama**                                | Serve o `llama3:8b` localmente                                  | Instalação e `ollama pull` separados                         |
| **LangChain**, **ChromaDB**               | Orquestração do agente e RAG                                    | Versões fixadas no `requirements.txt`                        |
| **Streamlit**                             | Interface (Carteira, Banco, Fintech)                            |                                                              |
| **Faker**, **Pandas**                     | Dados sintéticos para credenciais e experimento                 | Nenhum dado real é usado                                     |
| **Pytest**, **GitHub Actions**            | Testes por propriedade como evidência                           | LLM *mock* na integração contínua                            |
