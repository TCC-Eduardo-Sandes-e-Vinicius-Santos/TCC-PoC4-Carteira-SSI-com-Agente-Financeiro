# TCC-PoC4 Carteira SSI com Agente Financeiro

| Aluno                             | Matrícula |
| --------------------------------- | --------- |
| Eduardo Matheus dos Santos Sandes | 221008024 |
| Vinícius de Oliveira Santos       | 202017263 |

Esta Prova de Conceito (PoC) tem como objetivo demonstrar a aplicação conjunta dos *softgoals* **Privacidade [Dados]** e **Identidade Autossoberana** (SSI, *Self-Sovereign Identity*), conforme o SIG para Privacidade de Dados e o detalhamento do SIG de Identidade Autossoberana, este baseado nas onze propriedades levantadas por van Bokkem et al. (2019). O cenário é o do **KYC (*Know Your Customer*) financeiro reutilizável**: um banco emite uma credencial verificável ao titular, o titular a guarda em uma carteira local e a apresenta a uma fintech apenas com os atributos que consentir, enquanto um **agente de IA local** atende o titular sem nunca receber seus dados pessoais em claro.

Esta PoC é, de certa forma, a integração dos repositórios anteriores: dados anonimizados (PoC1), RAG com identidade (PoC2) e DLP com mascaramento de PII (PoC3), mas buscando o estado da arte queanto à privacidade e SSI através do uso de **blockchain** como âncora de confiança.

## Organização em Épicos

Esta PoC é dividida em quatro **épicos**. Cada épico agrupa um conjunto de histórias de usuário (ver `docs/historias-de-usuario.md`) e possui sua própria suíte de testes.

| Épico   | Tema                      | Resultado esperado                                                                                 | Situação      |
| ------- | ------------------------- | -------------------------------------------------------------------------------------------------- | ------------- |
| Épico 1 | Identidade                | Chaves, DID, `DIDRegistry`, recuperação social e portabilidade da carteira                         | Implementado  |
| Épico 2 | Credenciais               | Emissão, divulgação seletiva, verificação e revogação                                              | Implementado  |
| Épico 3 | Consentimento e Auditoria | Recibos de consentimento, revogação, trilha de auditoria e MFA                                     | Implementado  |
| Épico 4 | Agente de IA              | Detecção de PII, tokenização, RAG, agente condicionado ao consentimento e experimento de vazamento | Implementado  |

**Épico 1 entregue (US01, US02, US04, US05 e US20):** par de chaves secp256k1 e DID `did:ethr` gerados localmente, sem transação; carteira em arquivo único cifrado com AES-256-GCM e chave derivada por scrypt (N = 2^17, r = 8, p = 1), aberta com senha + TOTP; ocultação e exclusão de atributos; contrato `DIDRegistry` com operações do dono sob *timelock*, recuperação social por limiar de guardiões, veto e desativação; rotação de chave mantendo o DID; exportação/importação cifrada; resolução do DID só pela cadeia; e "Excluir identidade" com comprovante sem dado pessoal. Evidências em `tests/epico1/` (um arquivo por propriedade).

**Épico 2 entregue (US06, US07, US08, US21 e US22):** credencial KYC no modelo W3C VC 2.0 com uma *disclosure* `[sal, nome, valor]` por atributo (regra do SD-JWT, conferida contra os vetores da RFC 9901) e só os *digests* na credencial; assinatura do banco sobre o hash canônico e âncora do hash em `CredentialStatus`, aceita só de emissor do `IssuerRegistry`; o banco calcula `maior_de_18`, converte a renda em faixa, recusa menores de 18 anos e descarta os sais. A carteira revela só as *disclosures* escolhidas (atributos ocultos ou excluídos não saem) e assina o vínculo com o *challenge* do verificador. A fintech checa formato, *challenge* de uso único, assinatura do emissor, registro do emissor, validade, revogação, *disclosures*, consentimento do pedido e assinatura do titular, e recusa com o motivo. Retificação por reemissão: a carteira pede, o banco revalida, emite nova credencial e revoga a anterior. Evidências em `tests/epico2/`.

**Épico 3 entregue (US03, US09, US10, US11, US12, US23, US24, US25, US26 e US28):** antes do primeiro consentimento a carteira exige o aceite do aviso de privacidade (versão registrada no recibo; versão nova pede novo aceite). Aprovar um pedido gera um **recibo de consentimento** (atributos, finalidade, prazo, versão do aviso) assinado pelo titular numa autorização EIP-712; a fintech registra o hash no `ConsentRegistry` como *relayer*, e sem recibo vigente nada é liberado (expirado = inexistente). A revogação é assinada pelo titular e registrada na cadeia; a partir dela, verificações são negadas. Cada acesso gera um evento local (verificador, finalidade, atributos, data e sal) cujo hash a fintech grava no `AuditLog`; a carteira prova a integridade do histórico comparando-o com a cadeia. "Meus dados" mostra tudo o que há sobre o titular, com finalidade, base legal e retenção de cada operação, e exporta em JSON (W3C VC 2.0) ou cifrado. Prazos de `config/retencao.yaml` disparam expurgo na carteira e na fintech, com eventos sem dado pessoal. `python -m ssi_poc4.incident.drill` simula e contém os incidentes C1, C3 e C4 e gera registro e rascunho de comunicação. Os documentos de conformidade têm versão e data de revisão, verificadas em CI. Evidências em `tests/epico3/` e `tests/conformidade/`.

**Épico 4 entregue (US13 a US19 e US27):** detecção determinística de PII (CPF e CNPJ com dígito verificador, inclusive o CNPJ alfanumérico; telefone; e-mail; chave Pix; e o nome quando o titular se apresenta) e tokenização antes do LLM, com *vault* cifrado em AES-256-GCM só na sessão e detokenização apenas na exibição; ferramenta `solicitar_atributo` que consulta o `ConsentRegistry` a cada uso e libera a forma mínima (faixa, sim/não ou token); RAG com ChromaDB só sobre documentos públicos (`config/conhecimento/`); LLM local via Ollama, com endpoint validado como local e telemetria desligada; agente sem decisão de crédito (aviso, prompt e filtro no código); varredura do banco inteiro do nó comprovando que nenhum dado pessoal vai à cadeia; experimento de vazamento (100% de PII em claro no prompt sem o pipeline, 0% com ele nos formatos realistas) e auditoria de não discriminação com lacunas registradas em `docs/conformidade/auditoria-nao-discriminacao.md`. Evidências em `tests/epico4/` e nos notebooks.

A interface Streamlit (abas Carteira, Banco e Fintech) é construída de forma incremental ao longo dos épicos.

## Objetivos da PoC

1. **Identidade Autossoberana:** implementar as onze propriedades da SSI (Existência, Controle, Acesso, Transparência, Persistência, Portabilidade, Interoperabilidade, Consentimento, Minimalização, Proteção e Provabilidade), sendo a Provabilidade e a Interoperabilidade atendidas de forma parcial (ver Limitações).
2. **Blockchain:** utilizar um contrato Solidity em Ethereum local para registro de DIDs (com rotação de chave e recuperação social), emissores confiáveis, status de revogação de credenciais, recibos de consentimento e trilha de auditoria, **sem armazenar dado pessoal na cadeia**.
3. **Minimização [Dados] via divulgação seletiva:** permitir que o titular revele somente os atributos necessários à finalidade (ex.: faixa de renda em vez de renda exata), por meio de hashes com sal por atributo.
4. **Minimização [Dados] e Atribuir Token via Agente de IA:** utilizar um LLM local (`llama3.1:8b` via Ollama, com suporte a *tool calling*) como agente de atendimento, protegido por um pipeline que detecta PII, a substitui por tokens reversíveis apenas na máquina do titular e libera atributos somente mediante consentimento vigente.
5. **Segurança [Dados]:** cifrar dados em repouso (carteira e *vault*) com AES-256-GCM, usar ECC (secp256k1) para chaves e assinaturas, autenticação multifator (senha + TOTP, este como controle de interface) e auditoria de acessos.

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
| Persistência            | DID ancorado, rotação de chave e recuperação social com *timelock*      | 1     |
| Portabilidade           | Exportação cifrada da carteira; DID resolvível por qualquer verificador | 1     |
| Interoperabilidade (parcial) | Sintaxe `did:ethr`, modelo W3C VC 2.0 e *disclosures* do SD-JWT; registro de DID e envelope próprios | 2     |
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
│   ├── README.md                      # Especificação (DIDRegistry com timelock, relayer)
│   └── DIDRegistry.sol                # + IssuerRegistry, CredentialStatus, ConsentRegistry, AuditLog (Épicos 2 e 3)
│
├── src/
│   └── ssi_poc4/                      # pacote instalável (pip install -e .)
│       ├── paths.py                   # localiza contracts/, config/ e docs/ (repo ou Docker)
│       ├── preflight.py               # verifica cadeia e LLM antes de subir a interface
│       ├── identity/                  # keys.py, did.py, wallet_store.py (AES-GCM + scrypt)
│       ├── chain/                     # client.py (web3.py), deploy.py, compile.py (ABI/bytecode)
│       ├── credentials/               # schema.py, issuer.py, holder.py, verifier.py
│       ├── consent/                   # recibos de consentimento e auditoria
│       ├── privacy/                   # eliminação, retenção/expurgo, exportação
│       ├── incident/                  # contenção e registro de incidentes (simulação)
│       ├── agent/                     # pii_detector, token_vault, tools, rag, llm, agente, simulado
│       └── experiment/                # vazamento (US19) e não discriminação (US27)
│
├── tests/
│   ├── test_pacote.py                 # fumaça: pacote instalado e recursos localizados
│   ├── test_preflight.py              # configuração inconsistente falha cedo
│   ├── test_compile.py                # compilação dos contratos no build
│   ├── epico1/                        # um arquivo por propriedade
│   ├── epico2/
│   ├── epico3/
│   ├── epico4/
│   └── conformidade/                  # registro consistente, simulação de incidentes
│
├── notebooks/                         # Vazamento de PII (US19) e não discriminação (US27), Papermill / Colab
├── app/
│   └── streamlit_app.py               # Abas: Carteira, Banco, Fintech, Agente e Auditoria
│
├── config/retencao.yaml               # Prazos de retenção
├── config/conhecimento/               # Base pública do agente (RAG): produtos, política, FAQ
├── .github/workflows/ci.yml           # Testes, pip-audit e bandit
├── security/pip-audit-ignore.txt      # Vulnerabilidades aceitas, com justificativa
├── .streamlit/config.toml             # Telemetria desligada
├── .env.example
├── pyproject.toml                     # Metadados do pacote, ruff e cobertura
├── pytest.ini
├── scripts/
│   ├── fixar-imagens.sh               # fixa as imagens Docker por digest
│   └── atualizar-locks.sh             # regera os locks com hashes
├── Dockerfile                         # Estágios: builder (compila contratos), runtime (não-root, sem solc), dev
├── docker-compose.yml                 # Anvil (estado persistente), Ollama (perfil ia), app e testes
├── docker-compose.ollama-host.yml     # Opcional: expõe o Ollama no host (Opção B)
├── requirements.in / requirements.txt
├── requirements-dev.in / requirements-dev.txt
└── README.md
```

## Como Executar

### Pré-requisitos

1. **Docker** com Compose v2 (`docker compose`) **ou** Python 3.10 local.
2. Para o agente de IA real: ~6 GB de RAM livres para o `llama3.1:8b` (lento em CPU). O modelo precisa suportar *tool calling* (o `llama3:8b` não suporta). Sem Ollama, o agente roda com `SSI_LLM_BACKEND=mock`.

### Configuração

```bash
git clone git@github.com:TCC-Eduardo-Sandes-e-Vinicius-Santos/TCC-PoC4-Carteira-SSI-com-Agente-Financeiro.git
cd TCC-PoC4-Carteira-SSI-com-Agente-Financeiro
cp .env.example .env
```

**Opção A - Docker (recomendada):**

```bash
# Sem IA real (nó Ethereum + app com LLM mock): é o padrão do .env.example
docker compose up -d --build --wait

# Com IA real:
# 1) Uma única vez, com internet: baixa llama3.1:8b e nomic-embed-text para o volume do Ollama
docker compose --profile setup run --rm ollama-pull
# 2) No .env, descomente juntas as linhas SSI_LLM_BACKEND=ollama e COMPOSE_PROFILES=ia
docker compose up -d --build --wait

# Logs, parada e reinício do zero
docker compose logs -f app
docker compose --profile ia down          # para tudo (o --profile inclui o Ollama)
docker compose --profile ia down -v       # também apaga a cadeia e a carteira
```

A interface abre em `http://localhost:8501`. As portas são publicadas apenas em `127.0.0.1`.

- **Partida verificada:** antes do Streamlit, o app roda `python -m ssi_poc4.preflight`, que confere a cadeia e, com `SSI_LLM_BACKEND=ollama`, se o Ollama responde e tem os modelos. Se o perfil `ia` não estiver ativo ou os modelos não tiverem sido baixados, o container sai com a causa e o comando de correção no log (`docker compose logs app`), em vez de subir e falhar depois.
- **Estado da cadeia:** o Anvil grava o estado no volume `chain-state` a cada 10 s e ao parar, então DIDs, consentimentos e contratos sobrevivem a reinícios e ficam coerentes com a carteira (volume `wallet-data`).
- **Isolamento:** o Ollama roda só na rede interna, sem acesso à internet, e não publica porta no host.
- **Desempenho do LLM:** dentro do Docker o Ollama roda só em CPU, e cada resposta do `llama3.1:8b` pode levar dezenas de segundos. Opções, da maior para a menor melhoria: (1) Ollama instalado no próprio computador, que usa a GPU (inclusive Apple Silicon), com `OLLAMA_HOST_APP=http://host.docker.internal:11434` no `.env` e os modelos baixados nele (`ollama pull llama3.1:8b` e `ollama pull nomic-embed-text`); (2) GPU NVIDIA no container, com `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --wait`; (3) modelo menor, `OLLAMA_MODEL=llama3.2:3b`. O modelo fica carregado por 30 min entre mensagens (`OLLAMA_KEEP_ALIVE`), e o agente só oferece a ferramenta ao LLM quando a pergunta trata de um dado do titular. As regras ficam fixas no início do prompt e o contexto da base vai junto da pergunta, para o Ollama reaproveitar o cache do início do prompt entre mensagens.
- **Só CPU:** use o `llama3.2:3b`, enxugue o prompt com `SSI_RAG_K=2` (trechos da base), `SSI_AGENTE_HISTORICO=4` (mensagens anteriores) e `OLLAMA_NUM_PREDICT=200` (tamanho da resposta), e dê ao Docker/WSL todos os núcleos e memória suficiente (arquivo `%UserProfile%\.wslconfig`, seção `[wsl2]`, com `processors` e `memory`; depois `wsl --shutdown`).
- **Contratos:** são compilados durante o build; a imagem de execução recebe só ABI e bytecode, sem o compilador.

**Opção B - Python local (desenvolvimento):**

```bash
python3.10 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt   # dependências travadas (lock)
pip install --no-deps -e .            # o pacote ssi_poc4, em modo editável

docker compose up -d --wait chain     # nó Ethereum em 127.0.0.1:8545
python -m ssi_poc4.chain.compile      # contratos -> build/contracts/
```

Para o LLM real na Opção B, instale o Ollama no próprio computador (`ollama pull llama3.1:8b`) ou exponha o do Compose com `docker compose -f docker-compose.yml -f docker-compose.ollama-host.yml --profile ia up -d ollama`. Esse override dá ao container do Ollama acesso à internet; por isso não é o padrão.

O código é importado sempre como pacote (`from ssi_poc4.identity import ...`, `python -m ssi_poc4.incident.drill`), nunca via `src.`.

### Executando os Testes

```bash
pytest -m "not llm"                       # sem Ollama real (é o que roda no CI)
pytest tests/epico1 -v                    # só o Épico 1 (requer solc 0.8.24 instalado)
pytest tests/epico2 -v                    # só o Épico 2
pytest tests/epico3 tests/conformidade -v # Épico 3 e conformidade (PPSI)
pytest tests/epico4 -m "not llm" -v       # Épico 4 (agente com LLM simulado)
python -m ssi_poc4.incident.drill --cenario todos   # simulação de incidentes (C1, C3, C4)
pytest -m llm                             # com Ollama rodando (testes do agente real)
python -m ssi_poc4.experiment.vazamento --n 500 --seed 42           # US19 (resultados em notebooks/output)
python -m ssi_poc4.experiment.nao_discriminacao --n 200 --seed 7    # US27
papermill notebooks/experimento_vazamento_pii.ipynb notebooks/output/vazamento.ipynb -p n 500
docker compose --profile test run --rm tests    # o mesmo, dentro do Docker
```

Cada arquivo de teste corresponde a uma propriedade da SSI ou a um *softgoal* do SIG, e serve de evidência no capítulo de validação do TCC.

### Integração Contínua

O workflow `.github/workflows/ci.yml` roda em todo *push* e *pull request*, e semanalmente para o job de segurança:

| Job        | O que verifica                                                                                                            |
| ---------- | ------------------------------------------------------------------------------------------------------------------------- |
| `lint`     | `ruff check` e `ruff format --check`                                                                                      |
| `test`     | Testes dos épicos e de conformidade (PPSI) com cobertura; nó `eth-tester`, LLM *mock*                                     |
| `security` | `pip-audit` no lock (exceções justificadas em `security/pip-audit-ignore.txt`) e `bandit` (severidade alta falha o build) |
| `docker`   | Valida o Compose, constrói as imagens, confirma usuário não-root, imports e ausência do solc no runtime, sobe `chain` + `app` de ponta a ponta e verifica que o estado do Anvil sobrevive a um reinício |

### Dependências

| Arquivo                                        | Uso                                                     |
| ---------------------------------------------- | ------------------------------------------------------- |
| `requirements.in` / `requirements.txt`         | Execução (alto nível / lock compilado para Python 3.10) |
| `requirements-dev.in` / `requirements-dev.txt` | Testes, lint, segurança e notebooks                     |
| `pyproject.toml`                               | Pacote `ssi_poc4`; lê as dependências do `requirements.in` |

O `requirements.in` é a fonte única das dependências de execução: o `pyproject.toml` o lê como `dependencies`, e os locks (`.txt`) fixam as versões exatas. Para atualizar, rode os dois comandos, nesta ordem:

```bash
scripts/atualizar-locks.sh             # uv pip compile dos dois locks, com --generate-hashes
```

Com hashes no lock, o `pip install -r` passa a exigi-los automaticamente (no Docker e no CI). As imagens base do Docker são fixadas por digest com `scripts/fixar-imagens.sh --gravar`.

### Executando a Prova de Conceito

```bash
streamlit run app/streamlit_app.py
```

**Teste prático (roteiro):**
1. Na aba **Carteira**, crie a identidade (DID) e proteja-a com senha e TOTP (cadastre o segredo exibido num aplicativo autenticador). Nas subabas, teste o Épico 1: atributos (ocultar/excluir), rotação de chave, guardiões simulados (2 de 3) com veto e recuperação, exportação cifrada e "Excluir identidade". O expansor "Relógio da cadeia" avança o tempo do nó local para simular `OWNER_DELAY` e `RECOVERY_DELAY`; na aba **Fintech**, "Resolver DID" mostra o documento DID lido só da cadeia.
2. Na aba **Banco**, emita a credencial KYC para o DID do titular (com a carteira aberta, ela é entregue direto; o botão "Preencher com dados sintéticos" usa o Faker). Teste a recusa com uma data de nascimento de menor de 18 anos.
3. Na aba **Fintech**, envie um pedido de `maior_de_18` e `renda_faixa` para "Análise de crédito", com prazo de 30 dias.
4. Na aba **Carteira → Credenciais**, leia e aceite o aviso de privacidade (só na primeira vez), escolha o que revelar e clique em "Consentir e apresentar"; volte à **Fintech** e verifique: só esses dois atributos chegam, o consentimento é registrado no `ConsentRegistry` e o acesso no `AuditLog`. "Reenviar a mesma apresentação" demonstra a recusa por *replay*; revogar no **Banco** ou remover o banco do `IssuerRegistry` faz a próxima verificação ser recusada com o motivo. Em **Credenciais → Solicitar correção**, peça a retificação; o banco atende, reemite e revoga a anterior. Em **Consentimentos**, revogue o consentimento; na **Fintech**, "Executar expurgo" apaga o que ela guardava. **Meus dados** mostra o histórico de acessos conferido com a cadeia e exporta tudo; a aba **Auditoria** mostra a trilha pública (só hashes) e simula os incidentes C1, C3 e C4.
5. Na aba **Agente**, envie *"Meu CPF é 123.456.789-09, posso pedir crédito?"*. Sem consentimento vigente, o agente nega `maior_de_18` e `renda_faixa` e pede autorização; com o consentimento da etapa 4, responde com a faixa de renda (nunca o valor). Você vê o seu CPF na conversa, mas o expansor de cada resposta mostra que o LLM recebeu só `<CPF_1>`. Peça *"Qual é o meu score?"* (não consentido) e o agente nega; revogue o consentimento e a próxima pergunta volta a ser negada. "Encerrar atendimento" descarta a conversa e o *vault*.

---

## Conformidade e iPriv (PPSI 2.0)

Uma das métricas de avaliação desta PoC é o **iPriv** do PPSI 2.0, já aplicado às PoC2 (0,47) e PoC3 (0,55). Aqui, a conformidade é tratada como **requisito de projeto**: as metas de NIM foram definidas antes da implementação e cada uma é sustentada por funcionalidade, teste ou documento acoplado ao código.

- **Escopo:** 19 medidas dos Controles 19, 20, 23 e 25 (mesmo critério das PoC2 e PoC3, para comparabilidade). Os Controles 21, 22 e 24 ficam fora por falta de Encarregado, operadores contratados e transferência internacional.
- **Maiores ganhos esperados:** gestão de incidentes (20.1), RIPD (23.3), eliminação de dados (23.7), registro das operações (19.2 e 19.4), aviso de privacidade (25.6) e retificação (25.5).
- **Meta de projeto:** iPriv ≈ 0,82; **piso** com documentos prontos e evidência parcial ≈ 0,63. São metas, não notas: o NIM final é atribuído por inspeção do que existir no repositório.
- **Detalhes:** `docs/conformidade/ppsi-priorizacao.md`.

## Limitações Assumidas

- **Provabilidade parcial:** só é possível provar o que o emissor previu na emissão (ex.: `maior_de_18`, faixas de renda). Não há prova de conhecimento zero (ZKP) nesta PoC.
- **Pseudonimização, não anonimização:** DIDs, hashes de consentimento e guardiões registrados na cadeia são pseudônimos e podem permitir correlação. Consentimento e auditoria são enviados por *relayer* para que o endereço do titular não apareça como remetente, mas as operações do `DIDRegistry` partem do titular e os horários são públicos.
- **Interoperabilidade parcial:** o DID usa a sintaxe `did:ethr` e a credencial segue o modelo W3C VC 2.0 e a regra de *disclosures* do SD-JWT, mas o registro de DID (com guardiões e *timelock*) e o envelope/prova são próprios. Resolvers `did:ethr` e verificadores de terceiros não aceitam essas credenciais sem adaptação; o caminho de evolução é o SD-JWT VC (ver `docs/arquitetura.md`).
- **TOTP não protege o arquivo:** o TOTP é verificado pela aplicação, mas não entra na derivação da chave. Contra a cópia do arquivo da carteira, a proteção é a senha (com scrypt).
- **Recuperação social:** pressupõe maioria honesta de guardiões. O *timelock* protege contra roubo de chave, mas não contra conluio dos guardiões.
- **Sem eliminação on-chain:** por isso nenhum dado pessoal é gravado na cadeia; o direito de eliminação (LGPD, Art. 18) é exercido localmente, na carteira.
- **Detecção de PII:** baseada em regras com validação (sem segunda camada por LLM nesta PoC). PII escrita de forma ofuscada ("arroba", dígitos com sublinhado, celular sem DDD e sem separador) não é detectada; o experimento mede esse limite (`docs/conformidade/auditoria-nao-discriminacao.md`, lacuna L3).
- **Ambiente de teste:** a cadeia é local e não substitui uma rede pública ou permissionada em produção.
- **Controle 24 fora do iPriv:** a fintech é um ator simulado no mesmo ambiente; o compartilhamento titular → fintech é declarado como limitação.
- **Papéis simulados:** RIPD, registro de operações e plano de incidentes são exercícios técnicos, sem controlador ou titulares reais, e não substituem parecer jurídico.
- **Python 3.10:** a versão chega ao fim de suporte em outubro de 2026.