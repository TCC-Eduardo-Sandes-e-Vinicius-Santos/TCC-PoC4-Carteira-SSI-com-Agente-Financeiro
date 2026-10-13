# TCC-PoC4 Carteira SSI com Agente Financeiro

| Aluno                             | Matrícula |
| --------------------------------- | --------- |
| Eduardo Matheus dos Santos Sandes | 221008024 |
| Vinícius de Oliveira Santos       | 202017263 |

Esta Prova de Conceito (PoC) tem como objetivo demonstrar a aplicação conjunta dos *softgoals* **Privacidade [Dados]** e **Identidade Autossoberana** (SSI, *Self-Sovereign Identity*), conforme o SIG para Privacidade de Dados e o detalhamento do SIG de Identidade Autossoberana, este baseado nas onze propriedades levantadas por van Bokkem et al. (2019). O cenário é o do **KYC (*Know Your Customer*) financeiro reutilizável**: um banco emite uma credencial verificável ao titular, o titular a guarda em uma carteira local e a apresenta a uma fintech apenas com os atributos que consentir, enquanto um **agente de IA local** atende o titular sem nunca receber seus dados pessoais em claro.

Esta PoC é, de certa forma, a integração dos repositórios anteriores: dados anonimizados (PoC1), RAG com identidade (PoC2) e DLP com mascaramento de PII (PoC3), mas buscando o estado da arte queanto à privacidade e SSI através do uso de **blockchain** como âncora de confiança.

## Organização em Épicos

Esta PoC é dividida em quatro **épicos**. Cada épico agrupa um conjunto de histórias de usuário (ver `docs/historias-de-usuario.md`) e possui sua própria suíte de testes.

| Épico   | Tema                      | Resultado esperado                                                                                 |
| ------- | ------------------------- | -------------------------------------------------------------------------------------------------- |
| Épico 1 | Identidade                | Chaves, DID, `DIDRegistry`, recuperação social e portabilidade da carteira                         |
| Épico 2 | Credenciais               | Emissão, divulgação seletiva, verificação e revogação                                              |
| Épico 3 | Consentimento e Auditoria | Recibos de consentimento, revogação, trilha de auditoria e MFA                                     |
| Épico 4 | Agente de IA              | Detecção de PII, tokenização, RAG, agente condicionado ao consentimento e experimento de vazamento |

A interface Streamlit (abas Carteira, Banco e Fintech) é construída de forma incremental ao longo dos épicos.

## Objetivos da PoC

1. **Identidade Autossoberana:** implementar as onze propriedades da SSI (Existência, Controle, Acesso, Transparência, Persistência, Portabilidade, Interoperabilidade, Consentimento, Minimalização, Proteção e Provabilidade), sendo a Provabilidade atendida de forma parcial (ver Limitações).
2. **Blockchain:** utilizar um contrato Solidity em Ethereum local para registro de DIDs (com rotação de chave e recuperação social), emissores confiáveis, status de revogação de credenciais, recibos de consentimento e trilha de auditoria, **sem armazenar dado pessoal na cadeia**.
3. **Minimização [Dados] via divulgação seletiva:** permitir que o titular revele somente os atributos necessários à finalidade (ex.: faixa de renda em vez de renda exata), por meio de hashes com sal por atributo.
4. **Minimização [Dados] e Atribuir Token via Agente de IA:** utilizar um LLM local (`llama3:8b` via Ollama) como agente de atendimento, protegido por um pipeline que detecta PII, a substitui por tokens reversíveis apenas na máquina do titular e libera atributos somente mediante consentimento vigente.
5. **Segurança [Dados]:** cifrar dados em repouso (carteira e *vault*) com AES-256-GCM, usar ECC (secp256k1) para chaves e assinaturas, autenticação multifator (senha + TOTP) e auditoria de acessos.

## Contexto e Atores

| Ator         | Papel (modelo SSI)     | Componente                                                         |
| ------------ | ---------------------- | ------------------------------------------------------------------ |
| Banco        | Emissor                | Aba "Banco" (Streamlit) + `credentials/issuer.py`                  |
| Cliente      | Titular                | Aba "Carteira" (Streamlit) + `identity/` + `credentials/holder.py` |
| Fintech      | Verificador            | Aba "Fintech" (Streamlit) + `credentials/verifier.py`              |
| Agente de IA | Atendimento ao titular | `agent/` (LangChain + ChromaDB + Ollama)                           |

## Arquitetura e Fluxo de Dados

O processo está dividido em 5 etapas (ver `docs/arquitetura.md` para o detalhamento técnico):

1. **Criação da identidade:** o titular gera localmente uma chave secp256k1 e deriva um DID `did:ethr`. O DID existe sem transação; a cadeia só é acionada para rotação de chave ou configuração de guardiões.
2. **Emissão da credencial:** o banco monta a credencial com os atributos do cliente, cada um como uma *disclosure* `{salt, nome, valor}` entregue apenas ao titular. O banco assina a lista de hashes dos atributos e ancora o hash da credencial para fins de revogação.
3. **Consentimento:** a fintech solicita atributos para uma finalidade e prazo. A carteira exibe o pedido e o titular assina um recibo de consentimento, cujo hash é registrado na cadeia.
4. **Apresentação e verificação:** a carteira revela somente os atributos consentidos. A fintech verifica a assinatura do emissor, o registro do emissor como confiável, o status de revogação, o consentimento vigente e o *challenge* da sessão.
5. **Atendimento pelo agente de IA:** o texto do titular passa por detecção de PII e tokenização local antes de chegar ao LLM. Quando o agente precisa de um atributo, a ferramenta `solicitar_atributo` consulta o `ConsentRegistry` e nega o acesso se não houver consentimento vigente.

## Cobertura das Propriedades da SSI

| Propriedade             | Como é atendida                                                         | Épico |
| ----------------------- | ----------------------------------------------------------------------- | ----- |
| Existência              | DID gerado localmente, sem terceiros                                    | 1     |
| Controle                | Chave privada local; titular edita, oculta e revoga                     | 1     |
| Acesso                  | Tela com todos os atributos e histórico de acessos                      | 3     |
| Transparência           | Código aberto, documentação e testes públicos                           | todas |
| Persistência            | DID ancorado, com rotação de chave e recuperação social                 | 1     |
| Portabilidade           | Exportação cifrada da carteira; DID resolvível por qualquer verificador | 1     |
| Interoperabilidade      | DID/VC no padrão W3C e `did:ethr`                                       | 2     |
| Consentimento           | Recibo assinado com finalidade e validade                               | 3     |
| Minimalização           | Divulgação seletiva por hash com sal                                    | 2     |
| Proteção                | Nenhum dado pessoal na cadeia; eliminação local                         | 1, 3  |
| Provabilidade (parcial) | Assinatura do emissor + registro de emissores confiáveis                | 2     |

## Documentação

- `docs/arquitetura.md`: detalhamento técnico dos módulos, contratos, esquema da credencial, fluxos e modelo de ameaças.
- `docs/historias-de-usuario.md`: histórias de usuário e critérios de aceitação que orientaram os requisitos, com matriz de rastreabilidade para as propriedades da SSI e para as medidas do PPSI 2.0.
- `docs/conformidade/`: documentos de privacidade por design voltados ao índice **iPriv** do PPSI 2.0 (ver seção "Conformidade e iPriv").

---

## Estrutura de Diretórios

```text
root/
│
├── docs/
│   ├── historias-de-usuario.md
│   ├── arquitetura.md                 # Contratos, credenciais, DID, agente de IA
│   └── conformidade/                  # PPSI 2.0 / iPriv
│       ├── ppsi-priorizacao.md        # Medidas selecionadas, metas de NIM, evidências
│       ├── registro-de-operacoes.md   # Controle 19 (+ .yaml verificado por teste)
│       ├── ripd.md                    # Medida 23.3
│       ├── aviso-de-privacidade.md    # Medidas 25.1 e 25.6
│       ├── gestao-de-incidentes.md    # Medida 20.1
│       └── retencao-eliminacao-e-direitos-do-titular.md  # 23.7, 25.4, 25.5
│
├── contracts/
│   └── DIDRegistry.sol                # + IssuerRegistry, CredentialStatus, ConsentRegistry, AuditLog (Épicos 2 e 3)
│
├── src/
│   ├── identity/                      # keys.py, did.py, wallet_store.py (AES-GCM + scrypt)
│   ├── chain/                         # client.py (web3.py), deploy.py
│   ├── credentials/                   # schema.py, issuer.py, holder.py, verifier.py
│   ├── consent/                       # recibos de consentimento e auditoria
│   ├── privacy/                       # eliminação, retenção/expurgo, exportação
│   ├── incident/                      # contenção e registro de incidentes (simulação)
│   └── agent/                         # pii_detector.py, token_vault.py, rag.py, tools.py
│
├── tests/
│   ├── epico1/                        # um arquivo por propriedade
│   ├── epico2/
│   ├── epico3/
│   ├── epico4/
│   └── conformidade/                  # registro consistente, simulação de incidentes
│
├── notebooks/                         # Experimento de vazamento de PII (Papermill / Colab)
├── app/
│   └── streamlit_app.py               # Abas: Carteira, Banco e Fintech
│
├── config/retencao.yaml               # Prazos de retenção
├── .github/workflows/ci.yml           # Testes, pip-audit e bandit
├── Dockerfile
├── docker-compose.yml                 # Nó Ethereum local (Anvil) e, opcionalmente, Ollama
├── requirements.txt
└── README.md
```

## Como Executar

### Pré-requisitos

1. **Python 3.10** (restrição do projeto) e **Docker** instalados.
2. **Ollama** instalado e rodando. Baixe o modelo do agente:

```bash
ollama pull llama3:8b
```

> O `llama3:8b` consome cerca de 5 GB de RAM e é lento em CPU. Os testes automatizados usam um LLM *mock*; o modelo real é usado na demonstração e no experimento.

### Configuração do Ambiente

1. Clone o repositório e navegue até a pasta do projeto:

```bash
git clone git@github.com:TCC-Eduardo-Sandes-e-Vinicius-Santos/TCC-PoC4-Carteira-SSI-com-Agente-Financeiro.git
cd TCC-PoC4-Carteira-SSI-com-Agente-Financeiro
```

2. Suba o nó Ethereum local:

```bash
docker-compose up -d
```

3. Crie e ative um ambiente virtual Python 3.10:

```bash
python3.10 -m venv venv

# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate
```

4. Instale as dependências:

```bash
pip install -r requirements.txt
```

### Executando os Testes

```bash
pytest tests/ -v
```

Cada arquivo de teste corresponde a uma propriedade da SSI ou a um *softgoal* do SIG, e serve de evidência no capítulo de validação do TCC.

### Executando a Prova de Conceito

```bash
streamlit run app/streamlit_app.py
```

**Teste prático (roteiro):**
1. Na aba **Carteira**, crie a identidade (DID) e proteja-a com senha e TOTP.
2. Na aba **Banco**, emita a credencial KYC para o DID do titular.
3. Na aba **Fintech**, solicite `renda_faixa` e `maior_de_18` para "análise de crédito, 30 dias".
4. Na aba **Carteira**, aprove o pedido: apenas esses dois atributos serão revelados.
5. No chat do agente, envie *"Meu CPF é 123.456.789-09, posso pedir crédito?"*: o LLM receberá apenas `<CPF_1>`. Peça uma informação que não foi consentida e o agente deverá negar o acesso.

---

## Conformidade e iPriv (PPSI 2.0)

Uma das métricas de avaliação desta PoC é o **iPriv** do PPSI 2.0, já aplicado às PoC2 (0,47) e PoC3 (0,55). Aqui, a conformidade é tratada como **requisito de projeto**: as metas de NIM foram definidas antes da implementação e cada uma é sustentada por funcionalidade, teste ou documento acoplado ao código.

- **Escopo:** 19 medidas dos Controles 19, 20, 23 e 25 (mesmo critério das PoC2 e PoC3, para comparabilidade). Os Controles 21, 22 e 24 ficam fora por falta de Encarregado, operadores contratados e transferência internacional.
- **Maiores ganhos esperados:** gestão de incidentes (20.1), RIPD (23.3), eliminação de dados (23.7), registro das operações (19.2 e 19.4), aviso de privacidade (25.6) e retificação (25.5).
- **Meta de projeto:** iPriv ≈ 0,82; **piso** com documentos prontos e evidência parcial ≈ 0,63. São metas, não notas: o NIM final é atribuído por inspeção do que existir no repositório.
- **Detalhes:** `docs/conformidade/ppsi-priorizacao.md`.

## Limitações Assumidas

- **Provabilidade parcial:** só é possível provar o que o emissor previu na emissão (ex.: `maior_de_18`, faixas de renda). Não há prova de conhecimento zero (ZKP) nesta PoC.
- **Pseudonimização, não anonimização:** DIDs, hashes de consentimento e guardiões registrados na cadeia são pseudônimos e podem permitir correlação.
- **Sem eliminação on-chain:** por isso nenhum dado pessoal é gravado na cadeia; o direito de eliminação (LGPD, Art. 18) é exercido localmente, na carteira.
- **Detecção de PII:** depende de regras com validação e do desempenho do LLM, sujeita a falsos negativos.
- **Ambiente de teste:** a cadeia é local e não substitui uma rede pública ou permissionada em produção.
- **Controle 24 fora do iPriv:** a fintech é um ator simulado no mesmo ambiente; o compartilhamento titular → fintech é declarado como limitação.
- **Papéis simulados:** RIPD, registro de operações e plano de incidentes são exercícios técnicos, sem controlador ou titulares reais, e não substituem parecer jurídico.
- **Python 3.10:** a versão chega ao fim de suporte em outubro de 2026.