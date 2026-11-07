# Histórias de Usuário (US's)

## Introdução

<div align="justify">&emsp;&emsp;
As histórias de usuário são utilizadas para descrever de forma simples e objetiva as necessidades dos usuários dentro do sistema. Elas têm como foco apresentar o ponto de vista do usuário final, permitindo que a equipe de desenvolvimento compreenda claramente quais funcionalidades devem ser implementadas e qual valor será entregue. Esse método facilita a comunicação entre os envolvidos no projeto e garante que os requisitos estejam alinhados com as expectativas reais.
</div>

## Objetivo

<div align="justify">&emsp;&emsp;
Registrar e organizar as funcionalidades do sistema a partir da perspectiva do usuário, promovendo clareza e priorização das entregas. Dessa forma, é possível assegurar que cada funcionalidade agregue valor, mantenha o foco no usuário final e apoie o desenvolvimento incremental e iterativo do software.
</div>

## Metodologia

<div align="justify">&emsp;&emsp;
A metodologia adotada segue o padrão ágil, onde as histórias de usuário são escritas no formato: "Como [tipo de usuário], eu quero [funcionalidade] para [benefício esperado]". Cada história é complementada por critérios de aceitação, que especificam as condições necessárias para que a entrega seja considerada concluída.
</div>

---

## Matriz de Rastreabilidade

| Propriedade da SSI      | Histórias  | Épico |
| ----------------------- | ---------- | ----- |
| Existência              | US01       | 1     |
| Controle                | US02       | 1     |
| Acesso                  | US03       | 3     |
| Transparência           | US18       | todas |
| Persistência            | US04       | 1     |
| Portabilidade           | US05       | 1     |
| Interoperabilidade      | US06, US18 | 2     |
| Consentimento           | US09, US10 | 3     |
| Minimalização           | US07, US13 | 2 e 4 |
| Proteção                | US17, US20 | 1 e 3 |
| Provabilidade (parcial) | US06, US08 | 2     |

---

## Histórias

### Épico 1 - Identidade

---

### US01 - Criação Autônoma de Identidade

**Como** titular, **quero** criar minha identidade digital no meu próprio dispositivo **para que** eu não dependa de nenhum banco ou plataforma para existir digitalmente.

#### Critérios de Aceitação

- [x] O sistema deve gerar um par de chaves secp256k1 localmente e derivar um DID `did:ethr`.
- [x] A criação do DID não deve exigir transação na cadeia nem intervenção de terceiros.
- [x] O endereço do DID deve corresponder à chave pública gerada.

**Evidência:** `tests/epico1/test_existencia.py`; `src/ssi_poc4/identity/keys.py` e `did.py`.

---

### US02 - Controle sobre a Identidade

**Como** titular, **quero** guardar minhas credenciais e minha chave privada apenas na minha carteira **para que** somente eu possa consultá-las, atualizá-las ou ocultá-las.

#### Critérios de Aceitação

- [x] A carteira deve ser armazenada localmente, cifrada com AES-256-GCM e chave derivada de senha (scrypt).
- [x] Apenas o dono atual do DID pode alterar o registro correspondente na cadeia; terceiros devem receber falha (`revert`).
- [x] O titular deve poder ocultar ou excluir localmente qualquer atributo.

**Evidência:** `tests/epico1/test_controle.py`; `identity/wallet_store.py`, `contracts/DIDRegistry.sol` (`NotOwner`).

---

### US03 - Acesso aos Próprios Dados

**Como** titular, **quero** ver todos os meus atributos e o histórico de quem os acessou **para que** nenhum dado meu seja mantido oculto de mim.

#### Critérios de Aceitação

- [x] A carteira deve listar todos os atributos e credenciais do titular.
- [x] Cada acesso a um atributo deve aparecer no histórico, com verificador, finalidade e data.
- [x] O histórico local deve ser consistente com os hashes registrados no `AuditLog`.

**Evidência:** `tests/epico3/test_acesso.py`; `consent/auditoria.py`, Carteira → Meus dados.

---

### US04 - Persistência e Recuperação de Chave

**Como** titular, **quero** poder trocar minha chave e recuperar minha identidade caso eu a perca **para que** minha identidade seja duradoura e não precise ser refeita do zero.

#### Critérios de Aceitação

- [x] O titular deve poder rotacionar a chave mantendo o mesmo DID.
- [x] Com guardiões configurados, a troca de dono deve ser agendada quando o número de votos distintos atingir o limiar (ex.: 2 de 3) e só ser executada após `RECOVERY_DELAY`; 1 voto não basta.
- [x] Voto repetido do mesmo guardião deve ser rejeitado.
- [x] Alterar a lista de guardiões deve invalidar votos pendentes.
- [x] Troca de dono e de guardiões pelo dono devem ser agendadas (`OWNER_DELAY`) e poder ser vetadas pelo limiar de guardiões; executar antes do prazo deve reverter.
- [x] Com recuperação agendada, operações pendentes do dono devem ser canceladas e novas devem reverter; o dono não pode cancelar a recuperação.
- [x] O dono não pode ser guardião de si mesmo.
- [x] A identidade só deve ser encerrada por ação do titular (`deactivate`).

**Evidência:** `tests/epico1/test_persistencia.py`; `contracts/DIDRegistry.sol`, `identity/recovery.py`.

---

### US05 - Portabilidade da Identidade

**Como** titular, **quero** exportar minha identidade e usá-la em outro dispositivo ou serviço **para que** ela não fique presa a um único provedor.

#### Critérios de Aceitação

- [x] A carteira deve poder ser exportada em arquivo cifrado e importada em uma instância limpa.
- [x] Após a importação, o DID e as credenciais devem ser os mesmos.
- [x] O DID deve ser resolvível por qualquer verificador a partir da cadeia, sem depender do banco emissor.

**Evidência:** `tests/epico1/test_portabilidade.py`; `SessaoCarteira.exportar/importar`, `RegistroDID.resolver`.

---

### Épico 2 - Credenciais

---

### US06 - Emissão de Credencial Verificável

**Como** emissor (banco), **quero** emitir uma credencial KYC assinada ao titular **para que** ela possa ser verificada por terceiros sem que eles precisem me consultar a cada uso.

#### Critérios de Aceitação

- [x] A credencial deve seguir o modelo W3C VC 2.0 (`@context` v2, `type`, `issuer`, `holder`, `validFrom`, `validUntil` e `proof`).
- [x] Cada atributo deve virar uma *disclosure* `[salt, nome, valor]` (array JSON em base64url, salt aleatório de 16 bytes); a credencial contém apenas os *digests* `base64url(sha256(disclosure))` em `_sd`, como no SD-JWT.
- [x] Um teste deve conferir o *digest* contra um vetor de exemplo do SD-JWT (RFC 9901).
- [x] O hash da credencial deve ser ancorado em `CredentialStatus`.
- [x] O emissor deve constar no `IssuerRegistry`; credenciais de emissores não registrados devem ser rejeitadas na verificação.

**Evidência:** `tests/epico2/test_emissao.py`; `credentials/issuer.py`, `credentials/sd.py`, `contracts/IssuerRegistry.sol`, `contracts/CredentialStatus.sol`.

---

### US07 - Divulgação Seletiva (Minimalização)

**Como** titular, **quero** revelar somente os atributos necessários para cada pedido **para que** eu não precise expor, por exemplo, minha data de nascimento para provar que sou maior de idade.

#### Critérios de Aceitação

- [x] A carteira deve permitir escolher quais *disclosures* incluir na apresentação.
- [x] O verificador deve conseguir validar os atributos revelados sem receber os demais.
- [x] Deve existir o predicado `maior_de_18` e a faixa `renda_faixa`, evitando a divulgação de data de nascimento e renda exata.
- [x] A apresentação não deve permitir deduzir, a partir dos hashes, os valores dos atributos não revelados.

**Evidência:** `tests/epico2/test_minimizacao.py`; `credentials/holder.py` (`criar_apresentacao`).

---

### US08 - Verificação pelo Verificador

**Como** verificador (fintech), **quero** validar a autenticidade de uma credencial apresentada **para que** eu confie nos atributos sem verificar os documentos originais.

#### Critérios de Aceitação

- [x] O verificador deve checar: assinatura do emissor, emissor registrado, validade, revogação, hash de cada *disclosure*, consentimento vigente e *challenge* assinado pelo titular. *(Desde o Épico 3, o consentimento é o recibo assinado pelo titular e vigente no `ConsentRegistry`.)*
- [x] Qualquer falha deve rejeitar a apresentação com o motivo indicado.
- [x] Uma apresentação reutilizada com *challenge* antigo deve ser rejeitada.

**Evidência:** `tests/epico2/test_verificacao.py`; `credentials/verifier.py`.

---

### Épico 3 - Consentimento e Auditoria

---

### US09 - Consentimento Explícito

**Como** titular, **quero** aprovar cada pedido de dados informando finalidade e prazo **para que** nenhum atributo meu seja compartilhado sem minha autorização.

#### Critérios de Aceitação

- [x] A carteira deve exibir os atributos solicitados, o verificador, a finalidade e a validade antes de qualquer envio.
- [x] A aprovação deve gerar um recibo assinado com a chave do titular, cujo hash é registrado em `ConsentRegistry`.
- [x] Sem recibo vigente, nenhum atributo pode ser liberado.
- [x] Recibos expirados devem ser tratados como inexistentes.

**Evidência:** `tests/epico3/test_consentimento.py`; `consent/recibos.py`, `contracts/ConsentRegistry.sol` (EIP-712).

---

### US10 - Revogação de Consentimento

**Como** titular, **quero** revogar um consentimento a qualquer momento **para que** o verificador e o agente deixem de ter acesso aos meus dados.

#### Critérios de Aceitação

- [x] A revogação deve ser registrada na cadeia.
- [x] Após a revogação, novas verificações e chamadas do agente devem ser negadas. *(Verificações: testado. O agente, do Épico 4, consultará o mesmo `RegistroConsentimentos.vigente`, também coberto por teste.)*

**Evidência:** `tests/epico3/test_revogacao.py`; `recibos.revogar`, `ConsentRegistry.revoke`.

---

### US11 - Auditoria de Acessos

**Como** auditor, **quero** uma trilha verificável de acessos a atributos **para que** eu possa investigar acessos irregulares sem ver os dados em si.

#### Critérios de Aceitação

- [x] Cada acesso deve gerar um evento cujo hash é registrado em `AuditLog`.
- [x] O registro não deve conter valores de atributos, apenas metadados e hashes.
- [x] Deve ser possível comprovar a integridade do histórico local comparando-o aos hashes da cadeia.

**Evidência:** `tests/epico3/test_auditoria.py`; `contracts/AuditLog.sol`, `consent/auditoria.py`.

---

### US12 - Autenticação Multifator da Carteira

**Como** titular, **quero** proteger minha carteira com senha e código temporário **para que** quem souber só a minha senha não consiga usar a carteira pela aplicação, e quem copiar o arquivo precise quebrar uma senha forte protegida por scrypt.

#### Critérios de Aceitação

- [x] A abertura da carteira deve exigir senha e TOTP válidos.
- [x] Tentativas com TOTP incorreto ou expirado devem ser rejeitadas.
- [x] A criação da carteira deve impor uma política mínima de senha, e a derivação deve usar scrypt com parâmetros de produção (teste com a marca `slow`).
- [x] A documentação deve declarar que o TOTP é um controle de interface e não protege o arquivo contra ataque offline.

**Evidência:** `tests/epico3/test_autenticacao.py` e `tests/epico1/test_controle.py` (scrypt de produção, marca `slow`); `identity/mfa.py`.

---

### Épico 4 - Agente de IA

---

### US13 - Tokenização de PII antes do LLM

**Como** titular, **quero** que meus dados pessoais sejam substituídos por tokens antes de chegarem ao modelo de linguagem **para que** o LLM nunca processe meu CPF, e-mail ou telefone em claro.

#### Critérios de Aceitação

- [x] O texto deve passar por detecção de PII (CPF e CNPJ com validação de dígito verificador, telefone, e-mail e chave Pix) antes de compor o prompt.
- [x] Cada PII detectada deve ser substituída por um token (ex.: `<CPF_1>`) e o mapeamento mantido em *vault* local cifrado.
- [x] A detokenização deve ocorrer apenas na exibição ao titular, dentro da carteira.
- [x] O prompt enviado ao LLM não deve conter nenhuma PII detectada em claro.

**Evidência:** `tests/epico4/test_tokenizacao.py`, `tests/epico4/test_interface_agente.py`; `agent/pii_detector.py` (CPF/CNPJ com DV, inclusive CNPJ alfanumérico; telefone; e-mail; Pix EVP e copia e cola; nome após apresentação), `agent/token_vault.py` (AES-256-GCM com chave de sessão), `agent/agente.py` (revisão do prompt inteiro antes de cada chamada), `app/agente_ui.py` (detokenização só na exibição).

---

### US14 - Agente Condicionado ao Consentimento

**Como** titular, **quero** que o agente só use meus atributos quando houver consentimento vigente **para que** a IA respeite as mesmas regras que um verificador humano.

#### Critérios de Aceitação

- [x] A ferramenta `solicitar_atributo(nome, finalidade)` deve consultar o `ConsentRegistry` antes de liberar qualquer valor.
- [x] Sem consentimento vigente, a ferramenta deve negar e o agente deve informar que precisa de autorização.
- [x] O agente deve receber apenas o mínimo necessário (ex.: faixa em vez de valor exato).

**Evidência:** `tests/epico4/test_agente_consentimento.py` (inclusive revogação, expiração, DID desativado, credencial revogada e injeção de prompt); `agent/tools.py` (`FORMA_MINIMA`: predicado, faixa ou token; data de nascimento nunca).

---

### US15 - Processamento Local da IA

**Como** titular focado em privacidade, **quero** que toda a inferência ocorra na minha máquina **para que** meus textos nunca sejam enviados a APIs de terceiros.

#### Critérios de Aceitação

- [x] O LLM (`llama3.1:8b`, ou outro com suporte a *tool calling*) deve ser servido localmente via Ollama.
- [x] Um teste com a marca `llm` deve confirmar que o modelo configurado aceita a ferramenta `solicitar_atributo` (`bind_tools`).
- [x] O fluxo do agente não deve realizar requisições HTTP a APIs externas de IA.

**Evidência:** `tests/epico4/test_processamento_local.py` (marca `llm`: `bind_tools` e fluxo real; sem a marca: endpoint local, sem conexão externa mesmo com *tracing* ligado, dependências sem APIs de IA); `agent/local.py`, `agent/llm.py`, `preflight.py`.

---

### US16 - Atendimento com Base de Conhecimento Pública (RAG)

**Como** titular, **quero** perguntar sobre produtos e regras de crédito **para que** eu receba respostas fundamentadas sem que meus dados sejam usados para treinar ou alimentar a base.

#### Critérios de Aceitação

- [x] O ChromaDB deve indexar apenas documentos públicos (produtos, política de crédito, FAQ).
- [x] Nenhum dado pessoal do titular deve ser indexado ou persistido na base vetorial.

**Evidência:** `tests/epico4/test_rag.py` (inclusive ChromaDB persistente sem PII em disco); `agent/rag.py`, `config/conhecimento/`.

---

### US17 - Nenhum Dado Pessoal na Cadeia (Proteção)

**Como** titular, **quero** que meus dados pessoais nunca sejam gravados na blockchain **para que** eu possa exercer meu direito de eliminação (LGPD, Art. 18) e a imutabilidade não me prejudique.

#### Critérios de Aceitação

- [x] Os contratos devem armazenar apenas DIDs, hashes, validades e flags de status.
- [x] Um teste automatizado deve varrer eventos e *storage* e confirmar a ausência de dados pessoais.
- [x] A eliminação de dados deve ser feita localmente, na carteira, sem depender de alteração na cadeia.

**Evidência:** `tests/epico4/test_protecao_cadeia.py` (layout de *storage* dos contratos pelo solc; varredura do banco inteiro do nó, com controle negativo; eliminação local sem transação); também `tests/epico1/test_protecao.py` e `tests/epico2/test_protecao.py`.

---

### US18 - Transparência e Interoperabilidade

**Como** pesquisador ou integrador, **quero** código aberto e formatos padronizados **para que** eu possa auditar o sistema e reaproveitar a identidade em outros serviços.

#### Critérios de Aceitação

- [x] O repositório deve ser público, com documentação e testes.
- [x] Credenciais devem seguir o modelo W3C VC 2.0 e a regra de *disclosures* do SD-JWT; DIDs devem usar a sintaxe `did:ethr`.
- [x] A documentação deve declarar o que **não** é padrão (registro de DID próprio, envelope e tipo de prova) e o caminho para SD-JWT VC.
- [x] Não devem existir componentes proprietários ou serviços pagos obrigatórios.

**Evidência:** `tests/epico4/test_transparencia.py`; `docs/arquitetura.md` (Interoperabilidade), `LICENSE`.

---

### US19 - Experimento de Vazamento de PII

**Como** pesquisador, **quero** medir quanta PII chega ao prompt com e sem o pipeline de minimização **para que** o TCC tenha evidência quantitativa do ganho de privacidade.

#### Critérios de Aceitação

- [x] O experimento deve usar dados sintéticos (Faker) com CPFs válidos, sem nenhum dado real.
- [x] Devem ser comparados dois cenários: prompt direto ao LLM e prompt após o pipeline.
- [x] Os resultados (taxa de PII em claro no prompt, falsos negativos por tipo de PII) devem ser reproduzíveis por notebook (Papermill).

**Evidência:** `tests/epico4/test_experimentos.py`; `experiment/vazamento.py`, `notebooks/experimento_vazamento_pii.ipynb` (Papermill). Resultado (semente 42, 500 mensagens): PII em claro no prompt 100% sem pipeline e 0% com pipeline; 23,2% quando a amostra inclui escritas ofuscadas.

---

## Conformidade e Privacidade por Design (PPSI 2.0)

<div align="justify">&emsp;&emsp;
As histórias abaixo tornam implementáveis as medidas de privacidade do PPSI 2.0 priorizadas em <code>docs/conformidade/ppsi-priorizacao.md</code>. Elas foram escritas para que a conformidade resulte de funcionalidades e testes (privacidade por design), e não apenas de documentos. Cada história indica o épico em que será implementada. A numeração continua a das histórias anteriores.
</div>

| História | Épico | Medidas PPSI     |
| -------- | ----- | ---------------- |
| US20     | 1     | 23.7             |
| US21     | 2     | 25.5             |
| US22     | 2     | 23.5             |
| US23     | 3     | 25.1, 25.6       |
| US24     | 3     | 25.4, 19.2       |
| US25     | 3     | 23.7             |
| US26     | 3     | 20.1, 25.8       |
| US27     | 4     | 25.9             |
| US28     | 3     | 19.2, 19.4, 25.7 |

---

### US20 - Eliminação da Identidade e dos Dados Locais

**Como** titular, **quero** excluir minha identidade e todos os meus dados da carteira **para que** eu encerre o tratamento quando desejar e comprove que isso foi feito.

#### Critérios de Aceitação

- [x] A função "Excluir identidade" deve exigir senha e TOTP.
- [x] Antes de apagar, deve revogar todos os consentimentos vigentes e desativar o DID na cadeia. *(Desde o Épico 3, cada revogação é assinada pelo titular e registrada no `ConsentRegistry`; a desativação do DID também invalida todos os consentimentos.)*
- [x] Deve remover o arquivo da carteira, as *disclosures*, o *vault* e o histórico local.
- [x] Deve gerar um comprovante de eliminação (hash do DID, data, operações executadas) **sem dado pessoal**.
- [x] Após a eliminação, nenhuma credencial deve poder ser apresentada a partir da carteira removida.

**Evidência:** `tests/epico1/test_eliminacao.py` e `test_protecao.py`; `src/ssi_poc4/privacy/deletion.py`.

---

### US21 - Retificação de Atributos por Reemissão

**Como** titular, **quero** solicitar a correção de um atributo incorreto **para que** minhas decisões de crédito não sejam prejudicadas por dado errado.

#### Critérios de Aceitação

- [x] A carteira deve permitir solicitar a correção de um atributo ao banco.
- [x] O emissor deve validar o novo valor (CPF com dígito verificador, domínio dos enums, coerência entre `data_nascimento` e `maior_de_18`) antes de emitir.
- [x] O emissor deve emitir nova credencial e revogar o hash da anterior em `CredentialStatus`.
- [x] O verificador deve rejeitar apresentações da credencial revogada.
- [x] Valores inválidos devem ser rejeitados com mensagem clara.

**Evidência:** `tests/epico2/test_retificacao.py`; `Emissor.retificar`, `holder.solicitar_retificacao`.

---

### US22 - Emissão Apenas a Maiores de Idade

**Como** titular responsável por proteger o melhor interesse de crianças e adolescentes, **quero** que o emissor só emita a credencial KYC a quem tem 18 anos ou mais **para que** menores não sejam submetidos a esse tratamento.

#### Critérios de Aceitação

- [x] O emissor deve recusar a emissão quando `maior_de_18` for falso.
- [x] Um teste automatizado deve verificar a recusa para uma data de nascimento de menor.
- [x] A decisão deve constar no RIPD e no registro de operações.

**Evidência:** `tests/epico2/test_maioridade.py`; `credentials/schema.py` (`montar_claims`); RIPD (R10) e `registro-de-operacoes.yaml` (OP-02, `regras`).

---

### US23 - Aviso de Privacidade na Carteira

**Como** titular, **quero** ler um aviso de privacidade claro antes de consentir **para que** eu saiba quem trata meus dados, para quê, por quanto tempo e quais são meus direitos.

#### Critérios de Aceitação

- [x] A carteira deve exibir o `aviso-de-privacidade.md` antes do primeiro consentimento e permitir reabri-lo.
- [x] O recibo de consentimento deve registrar a versão do aviso (`notice_version`).
- [x] O aviso deve conter finalidade, forma e duração, contato, compartilhamento, responsabilidades e direitos (art. 9 da LGPD), em linguagem acessível.
- [x] Uma nova versão do aviso deve exigir novo aceite.

**Evidência:** `tests/epico3/test_aviso.py`; `consent/aviso.py`, campo `notice_version` do recibo.

---

### US24 - Meus Dados e Exportação Completa

**Como** titular, **quero** consultar tudo o que há sobre mim, com forma e duração de cada tratamento, e exportar tudo **para que** eu exerça meu direito de acesso e portabilidade sem custo.

#### Critérios de Aceitação

- [x] A tela "Meus dados" deve listar atributos, credenciais, recibos e histórico de acessos.
- [x] Deve exibir, por operação, finalidade, forma e prazo de retenção, a partir de `registro-de-operacoes.yaml`.
- [x] A exportação deve gerar arquivo JSON (modelo W3C VC 2.0) e/ou arquivo cifrado da carteira, gratuitamente.
- [x] Um teste deve confirmar que a exportação contém todos os dados exibidos na tela.

**Evidência:** `tests/epico3/test_meus_dados.py`; `privacy/export.py`, Carteira → Meus dados.

---

### US25 - Retenção e Expurgo Automático

**Como** titular, **quero** que meus dados sejam apagados quando o prazo ou o consentimento terminarem **para que** ninguém os mantenha além do necessário.

#### Critérios de Aceitação

- [x] Os prazos devem ser configuráveis em `config/retencao.yaml`.
- [x] A rotina `privacy/retention.py` deve remover recibos, histórico e dados do verificador que ultrapassarem o prazo.
- [x] Dados ligados a consentimento revogado ou expirado devem ser expurgados no verificador simulado.
- [x] Cada expurgo deve gerar um evento sem dado pessoal.

**Evidência:** `tests/epico3/test_retencao.py`; `privacy/retention.py`, `config/retencao.yaml`.

---

### US26 - Gestão de Incidentes com Dados Pessoais

**Como** auditor, **quero** um processo e um módulo de resposta a incidentes **para que** a PoC saiba conter, registrar e comunicar um incidente com dados pessoais.

#### Critérios de Aceitação

- [x] O plano `gestao-de-incidentes.md` deve definir funções, fases, critérios de gravidade, comunicação à ANPD e aos titulares e registro por no mínimo 5 anos.
- [x] O módulo `incident/` deve executar a contenção técnica de pelo menos os cenários C1 (chave comprometida), C3 (verificador) e C4 (emissor).
- [x] Cada simulação deve gerar um registro de incidente **sem dado pessoal** e um rascunho de comunicação.
- [x] Os cenários devem rodar em teste automatizado (`test_simulacao_incidente.py`).

**Evidência:** `tests/conformidade/test_simulacao_incidente.py`; `incident/drill.py` (`python -m ssi_poc4.incident.drill --cenario todos`), aba Auditoria.

---

### US27 - Auditoria de Não Discriminação do Pipeline

**Como** pesquisador, **quero** medir se a detecção de PII e o atendimento do agente variam por formato ou contexto **para que** o tratamento não seja discriminatório.

#### Critérios de Aceitação

- [x] O agente não deve tomar decisão de crédito; a política deve estar no aviso e no código.
- [x] O experimento deve medir a taxa de detecção de PII por formato (com pontuação, sem pontuação, com espaços, embutido em frase) e por contexto/origem de nomes sintéticos.
- [x] Diferenças relevantes entre grupos devem ser reportadas e, se houver, tratadas como lacuna.

**Evidência:** `tests/epico4/test_experimentos.py`; `experiment/nao_discriminacao.py`, `notebooks/auditoria_nao_discriminacao.ipynb`, `docs/conformidade/auditoria-nao-discriminacao.md` (lacunas L1 a L4 e tratamento); `agent/agente.py` (`contem_decisao_de_credito`), aviso de privacidade (seção 7).

---

### US28 - Conformidade Contínua em CI

**Como** desenvolvedor, **quero** que a integração contínua verifique a conformidade **para que** o registro de operações e as propriedades de segurança não se desatualizem.

#### Critérios de Aceitação

- [x] O CI deve rodar todos os testes dos épicos e `tests/conformidade/`.
- [x] `test_registro_consistente.py` deve falhar se um campo do esquema da credencial não constar em `registro-de-operacoes.yaml` ou se um dado pessoal estiver marcado como `on_chain`.
- [x] O CI deve executar `pip-audit` e `bandit` e falhar em achados de severidade alta.
- [x] Os documentos de conformidade devem ter versão e data de revisão.

**Evidência:** `tests/conformidade/test_registro_consistente.py`; `.github/workflows/ci.yml` (testes dos épicos, conformidade, `pip-audit`, `bandit`).