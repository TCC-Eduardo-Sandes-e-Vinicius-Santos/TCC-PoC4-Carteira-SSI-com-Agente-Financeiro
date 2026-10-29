# Arquitetura Técnica

## Introdução

<div align="justify">&emsp;&emsp;
Este documento descreve o funcionamento interno da PoC: os módulos que a compõem, como se comunicam, o fluxo desde a criação da identidade pelo titular até a verificação de uma credencial por um terceiro, e as decisões de design de segurança e privacidade adotadas, em especial: (i) o uso de blockchain apenas como âncora de confiança, sem armazenar dado pessoal; (ii) a divulgação seletiva por hash com sal; e (iii) a atuação de um agente de IA local que nunca recebe dados pessoais em claro. A finalidade do tratamento é viabilizar a verificação de identidade financeira (KYC) com controle do titular sobre seus dados. A implementação não compartilha dados com terceiros nem realiza transferência internacional.
</div>

> **Status:** Épicos 1 a 3 implementados e testados (`tests/epico1/` a `tests/epico3/`, `tests/conformidade/`): `identity/`, `chain/`, `credentials/`, `consent/`, `privacy/` e `incident/`, e os cinco contratos (`DIDRegistry`, `IssuerRegistry`, `CredentialStatus`, `ConsentRegistry` e `AuditLog`). O trecho do Épico 4 (`agent/`) continua como desenho-alvo.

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
        │                    │      │ Ollama (llama3.1:8b)│ │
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
- `did.py`: deriva o DID `did:ethr:0x<endereço>` a partir da chave pública. Como no ERC-1056, **o DID existe sem nenhuma transação**: o dono padrão é o próprio endereço. Isso atende **Existência** (*Gerar DID Local*, *Autoemitir Identidade*). O `DIDRegistry` da PoC é inspirado no ERC-1056, mas **não é** o registro canônico (tem guardiões e operações com atraso); por isso o DID é resolvido pelo `chain/client.py`, e não por resolvers `did:ethr` de terceiros (ver "Interoperabilidade").
- `recovery.py`: liga a carteira ao `DIDRegistry` para rotação de chave (agendar, concluir, cancelar), configuração de guardiões e recuperação social (**Persistência**).
- `mfa.py`: TOTP (`pyotp`) e política mínima de senha (12+ caracteres, 3 classes).
- `wallet_store.py`: guarda chave privada, *disclosures* das credenciais e o *vault* de tokens em arquivo local cifrado com **AES-256-GCM**, com chave derivada da senha por **scrypt**. Atende **Controle** (*Armazenar Dados Localmente*, *Acessar via Chaves Privadas*) e **Portabilidade** (exportação e importação do arquivo cifrado).
- **Autenticação multifator:** abertura da carteira com senha + TOTP (`pyotp`) (*Autenticar por Multifator*).
- **Limite do TOTP (controle de interface, não criptográfico):** o código TOTP é checado pela aplicação antes de liberar a carteira, mas o segredo TOTP precisa estar disponível *antes* de decifrar o arquivo e, por isso, não participa da derivação da chave. Quem copiar o arquivo da carteira faz ataque offline só contra a senha. A defesa contra roubo do arquivo é a senha forte (política mínima na criação) e o custo do scrypt (parâmetros de produção, ex.: N = 2^17, r = 8, p = 1, testados com a marca `slow`). O TOTP protege apenas o uso da carteira pela interface (ex.: dispositivo desbloqueado nas mãos de terceiros).

### `chain/` - Cliente Ethereum

- `client.py`: encapsula `web3.py` (backends `eth-tester` e `rpc`); assina as transações localmente com a chave da carteira, traduz os erros customizados dos contratos e avança o relógio em cadeias de desenvolvimento (simulação dos atrasos).
- `did_registry.py`: operações de alto nível do `DIDRegistry` (agendar, votar, vetar, executar, desativar) e resolução do DID.
- `compile.py` / `deploy.py`: compilam (`py-solc-x`, no build) e implantam os contratos. Com Anvil, o endereço implantado fica em `$SSI_DATA_DIR/implantacoes.json` e é reaproveitado entre reinícios. Nos testes usa-se `eth-tester`; na demonstração, um nó Anvil via Docker.

### `privacy/` - Direitos do titular

- `deletion.py` (US20): "Excluir identidade" com senha + TOTP; revoga consentimentos (*callback* do Épico 3), desativa o DID, sobrescreve e remove os arquivos locais e grava um comprovante sem dado pessoal (hash do DID, data e operações).

### Contratos Solidity

| Contrato           | Guarda                                                                                 | Épico |
| ------------------ | -------------------------------------------------------------------------------------- | ----- |
| `DIDRegistry`      | Dono atual do DID, versão, guardiões, limiar de recuperação, estado (ativo/desativado) | 1     |
| `IssuerRegistry`   | Endereços de emissores confiáveis                                                      | 2     |
| `CredentialStatus` | Hash da credencial e flag de revogação                                                 | 2     |
| `ConsentRegistry`  | Hash do recibo de consentimento, validade e revogação                                  | 3     |
| `AuditLog`         | Hash de eventos de acesso                                                              | 3     |

**Decisões relevantes do `DIDRegistry`:**

- **Operações do dono com atraso (*timelock*):** troca de dono e de guardiões são **agendadas** (`OWNER_DELAY`, ex.: 48 h) e podem ser vetadas pelo limiar de guardiões durante a janela. Desativação (`deactivate`) é imediata e só do dono.
- **Recuperação social:** o titular define guardiões e um limiar; quando votos distintos para o mesmo novo dono atingem o limiar, a troca é agendada (`RECOVERY_DELAY`, ex.: 24 h), cancela operações pendentes do dono e bloqueia novas até ser executada. O dono **não** pode cancelar a recuperação (senão quem roubou a chave também poderia). Cada mudança incrementa uma `version`, o que invalida votos pendentes. O dono não pode ser guardião de si mesmo.
- **Por que o atraso:** sem ele, a recuperação resolve a **perda** da chave, mas não o **roubo**: quem tem a chave troca o dono ou os guardiões antes de os guardiões reagirem. Com ele, os guardiões têm a janela para vetar a operação do atacante e agendar a recuperação. Isso responde à limitação de perda de chave que o artigo de van Bokkem et al. aponta para soluções em blockchain.
- **Risco residual:** conluio da maioria dos guardiões. O titular vê a recuperação agendada e pode, em último caso, desativar o DID. A lista de guardiões é pública (endereços pseudônimos), o que é registrado como limitação. Especificação completa em `contracts/README.md`.

### `credentials/` - Credencial Verificável com Divulgação Seletiva

Estrutura no modelo **W3C Verifiable Credentials Data Model 2.0**, com divulgação seletiva **no estilo SD-JWT** (mesma regra de *digest* das *disclosures*). O envelope e a prova são **próprios da PoC**: a credencial não é um SD-JWT VC nem usa uma suíte de prova registrada (ver "Interoperabilidade").

Arquivos: `schema.py` (atributos e validações), `sd.py` (disclosures, digests e hash canônico), `issuer.py` (emissão, revogação e retificação), `holder.py` (guarda e apresentação) e `verifier.py` (pedido e verificação). Os contratos ficam em `chain/credenciais.py` (`IssuerRegistry` e `CredentialStatus`).

```json
{
  "@context": ["https://www.w3.org/ns/credentials/v2"],
  "type": ["VerifiableCredential", "KYCFinanceiroCredential"],
  "id": "urn:uuid:7c1e...",
  "issuer": "did:ethr:0xBANCO...",
  "holder": "did:ethr:0xTITULAR...",
  "validFrom": "2026-10-11T12:00:00Z",
  "validUntil": "2027-10-11T12:00:00Z",
  "credentialSubject": { "id": "did:ethr:0xTITULAR..." },
  "credentialStatus": { "id": "eip155:31337:0xCredentialStatus...", "type": "PoC4CredentialStatus2026" },
  "_sd_alg": "sha-256",
  "_sd": ["9f8C...", "1aQx...", "c4Lw..."],
  "proof": {
    "type": "PoC4Secp256k1Signature2026",
    "created": "2026-10-11T12:00:00Z",
    "verificationMethod": "did:ethr:0xBANCO...#controller",
    "proofPurpose": "assertionMethod",
    "signature": "0x..."
  }
}
```

- **Disclosure e digest (regra do SD-JWT, RFC 9901):** cada atributo vira o array JSON `[salt, nome, valor]`, com salt aleatório de 16 bytes em base64url; a *disclosure* é esse JSON (UTF-8) em base64url e o *digest* é `base64url(sha256(disclosure))`. A codificação em array JSON elimina a ambiguidade da concatenação simples (`salt || nome || valor`, em que fronteiras diferentes podem gerar a mesma sequência de bytes). A lista `_sd` é ordenada, para não revelar a ordem dos atributos.
- **Disclosures:** `{salt, nome, valor}` entregues apenas ao titular e guardadas na carteira.
- **Assinatura:** o emissor assina (EIP-191, secp256k1) o `sha256` da credencial sem `proof`, canonicalizada (chaves ordenadas, sem espaços, UTF-8: o subconjunto do JCS/RFC 8785 para textos, inteiros, booleanos, listas e objetos; *floats* são recusados). O tipo `PoC4Secp256k1Signature2026` é **próprio**, declarado como tal para não sugerir conformidade com uma suíte registrada.
- **Âncora on-chain:** apenas o hash da credencial, em `CredentialStatus`, com o endereço do DID emissor e a chave que ancorou (`signer`). Só emissor do `IssuerRegistry`, agindo pela chave que hoje controla o seu DID, ancora. O verificador confere a assinatura contra o `signer`, o que mantém válidas as credenciais antigas depois de uma rotação de chave do banco. O DID do titular **não** vai à cadeia.
- **Emissão:** o banco calcula `maior_de_18` a partir da data e recusa menores (US22); a renda exata vira `renda_faixa` e é descartada; depois da entrega, guarda só id, hash, titular, datas e situação (**descarta os sais**).
- **Retificação (US21):** a carteira envia ao banco a credencial, as *disclosures* atuais e as correções, assinadas pela chave do titular. O banco confere que a credencial é dele e está vigente e que as *disclosures* batem com `_sd`, revalida tudo (CPF, enums, coerência data/predicado, maioridade), emite nova credencial e revoga a anterior.

| Claim                 | Tipo                                           | Observação                                                                                                                         |
| --------------------- | ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `nome_completo`       | string                                         |                                                                                                                                    |
| `cpf`                 | string                                         | CPF válido gerado com Faker                                                                                                        |
| `data_nascimento`     | data                                           | Raramente revelada                                                                                                                 |
| `maior_de_18`         | bool (predicado)                               | Substitui a data de nascimento                                                                                                     |
| `renda_faixa`         | enum (`ate_3k`, `3k_5k`, `5k_10k`, `10k_mais`) | Divulgação por faixa, sem ZKP                                                                                                      |
| `restricao_cadastral` | bool                                           |                                                                                                                                    |
| `score_faixa`         | enum                                           | Dado financeiro de risco elevado (perfilagem) usado no Épico 4. **Não é dado pessoal sensível** no sentido do art. 5º, II, da LGPD |

**Apresentação:** a carteira envia à fintech a credencial assinada, só as *disclosures* escolhidas (atributos ocultos ou excluídos pelo titular não podem sair) e um **vínculo** assinado pelo titular com o verificador (`aud`), o *challenge* (`nonce`), a finalidade e o hash da credencial com as *disclosures* reveladas (`sd_hash`, como no KB-JWT do SD-JWT). Isso liga a apresentação ao titular e ao pedido e impede *replay* e acréscimo de *disclosures* por intermediários.

**Verificação (`verifier.py`)**, na ordem; qualquer falha recusa com código e motivo:
1. Formato (W3C VC 2.0, `KYCFinanceiroCredential`).
2. *Challenge* emitido por este verificador, ainda não usado (é consumido na primeira tentativa), no prazo e com `aud` correto.
3. Assinatura do emissor, contra a chave registrada na âncora (credencial não ancorada ou alterada é recusada).
4. O emissor consta no `IssuerRegistry`.
5. Validade (`validFrom`/`validUntil`).
6. Revogação em `CredentialStatus`.
7. O *digest* de cada *disclosure* recebida está em `_sd`, sem atributo repetido.
8. Consentimento: só atributos pedidos e para a finalidade do pedido; no Épico 3, também o recibo vigente em `ConsentRegistry` (ponto de extensão `consulta_consentimento`).
9. Assinatura do vínculo pela chave que hoje controla o DID do titular, que deve estar ativo.

### `consent/` - Consentimento e Auditoria

- `aviso.py` (US23): versão do aviso lida da linha `**Versão:**` do próprio `aviso-de-privacidade.md`; sem aceite da versão atual não há consentimento, e versão nova pede novo aceite.
- `recibos.py` (US09, US10): o **recibo de consentimento** é um JSON com DID do titular, DID do verificador, atributos, finalidade, `emitido_em`, `valido_ate` (prazo proposto no pedido), `nonce` aleatório e `notice_version`. O hash canônico do recibo é autorizado pelo titular numa assinatura **EIP-712** `Consent(holder, verifier, receiptHash, validUntil)` (*Assinar Permissões*). Recibo expirado é tratado como inexistente.
- **Quem envia a transação:** o verificador registra o recibo no `ConsentRegistry` ao receber a apresentação (*relayer* da autorização do titular); a revogação é assinada pelo titular (EIP-712 `Revocation`) e enviada por um *relayer* (na PoC, a conta de desenvolvimento do nó). Assim o endereço do titular não aparece como remetente, o que reduz a ligação entre o DID e o horário de cada ação. Só as operações do `DIDRegistry` partem do endereço do titular. Se o recibo ainda não tinha sido registrado, a carteira o registra antes de revogar, para a autorização não ser reaproveitada.
- **Vigência na cadeia:** `ConsentRegistry.isValid` exige registro, não revogação, prazo, verificador correto e DID do titular ativo (desativar o DID invalida todos os consentimentos).
- `auditoria.py` (US03, US11): cada apresentação gera um evento local (verificador, finalidade, nomes dos atributos, hash do recibo, data e um **sal**). O hash do evento vai no vínculo assinado pelo titular e o verificador o grava no `AuditLog` após verificar; sem o sal o hash não revela nada. A carteira compara o histórico local com a cadeia (integridade e confirmação de cada acesso).

### `privacy/` e `incident/` - Direitos do titular e incidentes

- `export.py` (US24): "Meus dados" (atributos, credenciais com *disclosures*, recibos, acessos, histórico e, por operação, finalidade, base legal e retenção do `registro-de-operacoes.yaml`) e exportação em JSON; segredos só na exportação cifrada.
- `retention.py` (US25): expurgo na carteira (recibos e histórico fora do prazo) e no verificador (dados cujo consentimento acabou), com eventos sem dado pessoal; prazos em `config/retencao.yaml`.
- `incident/drill.py` (US26): simula C1, C3 e C4 em cadeia isolada, executa a contenção com os componentes reais e gera registro sem dado pessoal e rascunho de comunicação.

### `agent/` - Agente de IA Local

Implementa *Minimizar com Agente de IA*, *Atribuir Token* e *Fazer Filtragem Local*. O agente atende o titular **em nome da fintech**, roda no processo da carteira e segue as mesmas regras de um verificador.

1. **`pii_detector.py` (US13):** detecta CPF e CNPJ (com dígito verificador, inclusive o CNPJ alfanumérico de 2026), telefone (DDD válido, com ou sem +55), e-mail e chave Pix (aleatória e "copia e cola") por regras, em ordem de prioridade e sem sobreposição. Também detecta o **nome** logo após uma apresentação ("sou", "me chamo", "meu nome é"), em qualquer escrita (letras e marcas combinantes Unicode), porque a auditoria de não discriminação mostrou que o nome influenciava a recuperação (US27). Diferente da PoC3, o detector determinístico é a primeira (e, nesta PoC, única) camada.
2. **`token_vault.py`:** substitui cada PII por um token (`<CPF_1>`, `<NOME_1>`); o mesmo dado normalizado recebe o mesmo token na sessão. O mapeamento fica cifrado com **AES-256-GCM** sob uma chave aleatória de sessão, e o índice usa HMAC, então nem ele guarda o valor em claro. Conforme `config/retencao.yaml`, o *vault* não vai a disco e é descartado ao fim da sessão (fechar a carteira ou "Encerrar atendimento"). A detokenização ocorre só na exibição, em `app/agente_ui.py`.
3. **`rag.py` (US16):** ChromaDB embarcado em `$SSI_DATA_DIR/chroma` (telemetria desligada), uma coleção por modelo de *embeddings*, com os documentos públicos de `config/conhecimento/` (produtos, política de crédito, FAQ). A indexação recusa trecho fora dessa pasta ou com PII; um manifesto com o hash dos documentos reconstrói a base quando eles mudam. A consulta usa o texto já tokenizado. `SSI_RAG_STORE=memoria` usa o `InMemoryVectorStore` (testes).
4. **`tools.py` (US14):** `solicitar_atributo(nome, finalidade)` procura um recibo da carteira para a fintech, a finalidade e o atributo e **consulta `ConsentRegistry.isValid` a cada chamada** (revogação, expiração e DID desativado valem na hora); a credencial de origem não pode estar revogada nem o atributo oculto. Libera a **forma mínima** (`FORMA_MINIMA`): predicados como sim/não, renda e score como faixa, CPF e nome só como token, data de nascimento nunca. Cada chamada gera evento no histórico local, sem o valor.
5. **`agente.py`:** o laço de atendimento, explícito e auditável (sem *framework* de agentes): até 4 rodadas de LLM e ferramenta. Antes de cada chamada, o prompt inteiro (inclusive resultados de ferramenta e trechos da base) é **revisado** pelo detector e tokenizado de novo se preciso; só `solicitar_atributo` é aceita; uma resposta que anuncie aprovação, recusa, limite ou taxa é trocada por um aviso padrão (**sem decisão de crédito**, US27). A `Resposta` traz exatamente o que o modelo recebeu, exibido ao titular.
6. **`llm.py` e `local.py` (US15):** `SSI_LLM_BACKEND=ollama` usa `ChatOllama` (`llama3.1:8b`, `temperature` 0,1) e `OllamaEmbeddings` (`nomic-embed-text`); `mock` usa `simulado.ModeloSimulado`, determinístico e com *tool calling*, e *embeddings* por *hashing*. Não há backend para APIs de terceiros. O `OLLAMA_HOST` precisa ser local (loopback, rede privada, nome de serviço do Compose): `preflight` e `llm` recusam um endereço público. O *tracing* do LangChain/LangSmith e a telemetria do ChromaDB são desligados no processo. **O modelo precisa suportar *tool calling*** no Ollama; o `llama3:8b` não suporta e falha com "does not support tools". Alternativas: `qwen2.5:7b`, `llama3.2:3b`. Testes com a marca `llm` verificam `bind_tools` e o fluxo real.

**Fluxo de uma mensagem:** texto do titular → `pii_detector` → `token_vault` → prompt tokenizado + contexto RAG → revisão do prompt → LLM → eventual `solicitar_atributo` (checa o `ConsentRegistry`) → filtro de decisão de crédito → resposta tokenizada → detokenização local → exibição.

**Experimentos (`experiment/`, US19 e US27):** `vazamento.py` mede a PII em claro no prompt com e sem o pipeline; `nao_discriminacao.py` mede a detecção por formato e por origem do nome e o atendimento por origem do nome, e lista as lacunas. Dados sintéticos (Faker, semente fixa), reproduzíveis pelos notebooks em `notebooks/` (Papermill) ou pela linha de comando.

---

## Interoperabilidade: o que é padrão e o que não é

A propriedade **Interoperabilidade** é atendida de forma **parcial**, e o texto do TCC deve refletir isso:

| Elemento                     | Situação na PoC                                                                 | Padrão? |
| ---------------------------- | ------------------------------------------------------------------------------- | ------- |
| Sintaxe do DID               | `did:ethr:0x<endereço>`                                                          | Sim     |
| Resolução do DID             | Registro próprio (`DIDRegistry` com guardiões e *timelock*), resolvido pelo cliente da PoC | Não     |
| Modelo de dados da credencial | Campos do W3C VC Data Model 2.0 (`@context` v2, `validFrom`, `validUntil`)       | Sim     |
| Divulgação seletiva          | *Disclosures* e *digests* na regra do SD-JWT (RFC 9901)                          | Sim     |
| Envelope e prova             | JSON assinado com secp256k1, tipo de prova próprio                              | Não     |

**Caminho de evolução:** emitir a credencial como **SD-JWT VC** (IETF), com `ES256K` sobre a mesma chave secp256k1. Como as *disclosures* já seguem a regra do SD-JWT, a mudança fica no envelope (JWT em vez de JSON + `proof`). A resolução por resolvers `did:ethr` de terceiros exigiria usar o `EthereumDIDRegistry` canônico e mover a recuperação para um contrato que seja o dono do DID.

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
| Autenticar por Multifator                                                                     | Senha + TOTP (controle de interface; ver limite em `identity/`) |
| Implementar RBAC                                                                              | Papéis titular, emissor e verificador                        |
| Auditoria                                                                                     | `AuditLog` on-chain + histórico local                        |
| Fazer Backup / Replicar Dados                                                                 | Exportação cifrada da carteira; estado replicado pela cadeia |
| Gerar DID Local / Autoemitir Identidade / Implementar DIDs                                    | `identity/did.py`, `DIDRegistry`                             |
| Armazenar Dados Localmente / Acessar via Chaves Privadas                                      | `wallet_store.py`                                            |
| Assinar Permissões                                                                            | Recibo de consentimento                                      |
| Implementar Mecanismo de Verificação                                                          | `verifier.py`                                                |
| Exportar Identidade Estruturada                                                               | Credencial JSON no modelo W3C VC 2.0 (envelope próprio)      |
| Abrir Código-Fonte / Explicar Funcionamento / Ser Gratuito / Possuir Arquitetura Independente | Repositório público e esta documentação                      |

Fora do escopo desta PoC (nós OR do SIG): k-anonimato, l-diversidade, t-proximidade e perturbação (cobertos na PoC1); TLS (a demonstração roda em ambiente local, ver Limitações); criptografia assimétrica de dados e homomórfica.

---

## Modelo de Ameaças (resumo)

| Ameaça                               | Mitigação atual                                                 | Limitação conhecida                                                              |
| ------------------------------------ | --------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Perda da chave privada do titular    | Recuperação social por guardiões; exportação cifrada            | Guardiões são públicos e pseudônimos                                             |
| Roubo da chave privada do titular    | Operações do dono com *timelock* e veto dos guardiões; recuperação que bloqueia o dono | Conluio da maioria dos guardiões; janela de atraso exige reação do titular/guardiões |
| Dado pessoal exposto na cadeia       | Apenas DIDs, hashes e status; teste varre eventos e *storage*   | Hashes ligados a um DID são pseudonimização, não anonimização                    |
| Correlação entre apresentações       | Divulgação seletiva e *challenge* por sessão                    | O DID é um identificador estável; não há DID por relação                         |
| Correlação pelo remetente on-chain   | Consentimento e auditoria enviados por *relayer* com autorização EIP-712 | Operações do `DIDRegistry` ainda partem do endereço do titular; horários são públicos |
| *Replay* de apresentação             | *Challenge* assinado pelo titular                               | Depende de o verificador gerar nonces únicos                                     |
| Emissor malicioso ou comprometido    | `IssuerRegistry` e revogação                                    | A confiança no emissor continua centralizada (Provabilidade parcial)             |
| Atributos além do que foi consentido | Verificação de consentimento on-chain e na ferramenta do agente | Verificador pode reter o que recebeu; fora do controle técnico                   |
| Vazamento de PII ao LLM              | Detecção + tokenização antes do prompt                          | Falsos negativos da detecção; injeção de prompt pode tentar induzir a ferramenta |
| Roubo do arquivo da carteira         | AES-256-GCM e scrypt com parâmetros fortes; política de senha   | Ataque offline só contra a senha: o TOTP **não** protege este cenário            |
| Comunicação sem TLS na demonstração  | Ambiente local isolado                                          | Em produção, TLS é obrigatório                                                   |

---

## Dependências Externas

| Componente                                | Papel                                                           | Observação                                                   |
| ----------------------------------------- | --------------------------------------------------------------- | ------------------------------------------------------------ |
| **Ethereum local** (`eth-tester` / Anvil) | Ledger de DIDs, emissores, revogação, consentimento e auditoria | `eth-tester` nos testes, Anvil via Docker na demonstração    |
| **web3.py**, **py-solc-x**                | Interação com a cadeia e compilação dos contratos               | Se houver erro de opcode, compilar com `evm_version="paris"` |
| **eth-account**, **cryptography**         | Chaves secp256k1, assinaturas, AES-GCM, scrypt                  |                                                              |
| **pyotp**                                 | TOTP para MFA                                                   |                                                              |
| **Ollama**                                | Serve o `llama3.1:8b` localmente                                | Modelo com suporte a *tool calling*; `ollama pull` separado  |
| **LangChain**, **ChromaDB**               | Orquestração do agente e RAG                                    | Versões fixadas no `requirements.txt`                        |
| **Streamlit**                             | Interface (Carteira, Banco, Fintech)                            |                                                              |
| **Faker**, **Pandas**                     | Dados sintéticos para credenciais e experimento                 | Nenhum dado real é usado                                     |
| **Pytest**, **GitHub Actions**            | Testes por propriedade como evidência                           | LLM *mock* na integração contínua                            |
