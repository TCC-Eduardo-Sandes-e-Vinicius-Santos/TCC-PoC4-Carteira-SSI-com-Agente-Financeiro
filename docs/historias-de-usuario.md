# Histórias de Usuário (US's)

## Introdução

<div align="justify">&emsp;&emsp;
As histórias de usuário são utilizadas para descrever de forma simples e objetiva as necessidades dos usuários dentro do sistema. Elas têm como foco apresentar o ponto de vista do usuário final, permitindo que a equipe de desenvolvimento compreenda claramente quais funcionalidades devem ser implementadas e qual valor será entregue. Esse método facilita a comunicação entre os envolvidos no projeto e garante que os requisitos estejam alinhados com as expectativas reais.
</div>

## Objetivo

<div align="justify">&emsp;&emsp;
O objetivo principal das histórias de usuário é registrar e organizar as funcionalidades do sistema a partir da perspectiva do usuário, promovendo clareza e priorização das entregas. Dessa forma, é possível assegurar que cada funcionalidade agregue valor, mantenha o foco no usuário final e apoie o desenvolvimento incremental e iterativo do software.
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
| Proteção                | US17       | 1 e 3 |
| Provabilidade (parcial) | US06, US08 | 2     |

---

## Histórias

### Épico 1 - Identidade

---

### US01 - Criação Autônoma de Identidade

**Como** titular, **quero** criar minha identidade digital no meu próprio dispositivo **para que** eu não dependa de nenhum banco ou plataforma para existir digitalmente.

#### Critérios de Aceitação

[ ] O sistema deve gerar um par de chaves secp256k1 localmente e derivar um DID `did:ethr`.
[ ] A criação do DID não deve exigir transação na cadeia nem intervenção de terceiros.
[ ] O endereço do DID deve corresponder à chave pública gerada.

---

### US02 - Controle sobre a Identidade

**Como** titular, **quero** guardar minhas credenciais e minha chave privada apenas na minha carteira **para que** somente eu possa consultá-las, atualizá-las ou ocultá-las.

#### Critérios de Aceitação

[ ] A carteira deve ser armazenada localmente, cifrada com AES-256-GCM e chave derivada de senha (scrypt).
[ ] Apenas o dono atual do DID pode alterar o registro correspondente na cadeia; terceiros devem receber falha (`revert`).
[ ] O titular deve poder ocultar ou excluir localmente qualquer atributo.

---

### US03 - Acesso aos Próprios Dados

**Como** titular, **quero** ver todos os meus atributos e o histórico de quem os acessou **para que** nenhum dado meu seja mantido oculto de mim.

#### Critérios de Aceitação

[ ] A carteira deve listar todos os atributos e credenciais do titular.
[ ] Cada acesso a um atributo deve aparecer no histórico, com verificador, finalidade e data.
[ ] O histórico local deve ser consistente com os hashes registrados no `AuditLog`.

---

### US04 - Persistência e Recuperação de Chave

**Como** titular, **quero** poder trocar minha chave e recuperar minha identidade caso eu a perca **para que** minha identidade seja duradoura e não precise ser refeita do zero.

#### Critérios de Aceitação

[ ] O titular deve poder rotacionar a chave mantendo o mesmo DID.
[ ] Com guardiões configurados, o dono deve mudar quando o número de votos distintos atingir o limiar (ex.: 2 de 3); 1 voto não basta.
[ ] Voto repetido do mesmo guardião deve ser rejeitado.
[ ] Alterar a lista de guardiões deve invalidar votos pendentes.
[ ] A identidade só deve ser encerrada por ação do titular (`deactivate`).

---

### US05 - Portabilidade da Identidade

**Como** titular, **quero** exportar minha identidade e usá-la em outro dispositivo ou serviço **para que** ela não fique presa a um único provedor.

#### Critérios de Aceitação

[ ] A carteira deve poder ser exportada em arquivo cifrado e importada em uma instância limpa.
[ ] Após a importação, o DID e as credenciais devem ser os mesmos.
[ ] O DID deve ser resolvível por qualquer verificador a partir da cadeia, sem depender do banco emissor.

---

### Épico 2 - Credenciais

---

### US06 - Emissão de Credencial Verificável

**Como** emissor (banco), **quero** emitir uma credencial KYC assinada ao titular **para que** ela possa ser verificada por terceiros sem que eles precisem me consultar a cada uso.

#### Critérios de Aceitação

[ ] A credencial deve seguir o formato W3C VC (`@context`, `type`, `issuer`, `holder`, datas e `proof`).
[ ] Cada atributo deve virar uma *disclosure* `{salt, nome, valor}` com salt aleatório de 16 bytes; a credencial contém apenas os hashes.
[ ] O hash da credencial deve ser ancorado em `CredentialStatus`.
[ ] O emissor deve constar no `IssuerRegistry`; credenciais de emissores não registrados devem ser rejeitadas na verificação.

---

### US07 - Divulgação Seletiva (Minimalização)

**Como** titular, **quero** revelar somente os atributos necessários para cada pedido **para que** eu não precise expor, por exemplo, minha data de nascimento para provar que sou maior de idade.

#### Critérios de Aceitação

[ ] A carteira deve permitir escolher quais *disclosures* incluir na apresentação.
[ ] O verificador deve conseguir validar os atributos revelados sem receber os demais.
[ ] Deve existir o predicado `maior_de_18` e a faixa `renda_faixa`, evitando a divulgação de data de nascimento e renda exata.
[ ] A apresentação não deve permitir deduzir, a partir dos hashes, os valores dos atributos não revelados.

---

### US08 - Verificação pelo Verificador

**Como** verificador (fintech), **quero** validar a autenticidade de uma credencial apresentada **para que** eu confie nos atributos sem verificar os documentos originais.

#### Critérios de Aceitação

[ ] O verificador deve checar: assinatura do emissor, emissor registrado, validade, revogação, hash de cada *disclosure*, consentimento vigente e *challenge* assinado pelo titular.
[ ] Qualquer falha deve rejeitar a apresentação com o motivo indicado.
[ ] Uma apresentação reutilizada com *challenge* antigo deve ser rejeitada.

---

### Épico 3 - Consentimento e Auditoria

---

### US09 - Consentimento Explícito

**Como** titular, **quero** aprovar cada pedido de dados informando finalidade e prazo **para que** nenhum atributo meu seja compartilhado sem minha autorização.

#### Critérios de Aceitação

[ ] A carteira deve exibir os atributos solicitados, o verificador, a finalidade e a validade antes de qualquer envio.
[ ] A aprovação deve gerar um recibo assinado com a chave do titular, cujo hash é registrado em `ConsentRegistry`.
[ ] Sem recibo vigente, nenhum atributo pode ser liberado.
[ ] Recibos expirados devem ser tratados como inexistentes.

---

### US10 - Revogação de Consentimento

**Como** titular, **quero** revogar um consentimento a qualquer momento **para que** o verificador e o agente deixem de ter acesso aos meus dados.

#### Critérios de Aceitação

[ ] A revogação deve ser registrada na cadeia.
[ ] Após a revogação, novas verificações e chamadas do agente devem ser negadas.

---

### US11 - Auditoria de Acessos

**Como** auditor, **quero** uma trilha verificável de acessos a atributos **para que** eu possa investigar acessos irregulares sem ver os dados em si.

#### Critérios de Aceitação

[ ] Cada acesso deve gerar um evento cujo hash é registrado em `AuditLog`.
[ ] O registro não deve conter valores de atributos, apenas metadados e hashes.
[ ] Deve ser possível comprovar a integridade do histórico local comparando-o aos hashes da cadeia.

---

### US12 - Autenticação Multifator da Carteira

**Como** titular, **quero** proteger minha carteira com senha e código temporário **para que** o roubo do arquivo ou da senha isolado não dê acesso às minhas credenciais.

#### Critérios de Aceitação

[ ] A abertura da carteira deve exigir senha e TOTP válidos.
[ ] Tentativas com TOTP incorreto ou expirado devem ser rejeitadas.

---

### Épico 4 - Agente de IA

---

### US13 - Tokenização de PII antes do LLM

**Como** titular, **quero** que meus dados pessoais sejam substituídos por tokens antes de chegarem ao modelo de linguagem **para que** o LLM nunca processe meu CPF, e-mail ou telefone em claro.

#### Critérios de Aceitação

[ ] O texto deve passar por detecção de PII (CPF e CNPJ com validação de dígito verificador, telefone, e-mail e chave Pix) antes de compor o prompt.
[ ] Cada PII detectada deve ser substituída por um token (ex.: `<CPF_1>`) e o mapeamento mantido em *vault* local cifrado.
[ ] A detokenização deve ocorrer apenas na exibição ao titular, dentro da carteira.
[ ] O prompt enviado ao LLM não deve conter nenhuma PII detectada em claro.

---

### US14 - Agente Condicionado ao Consentimento

**Como** titular, **quero** que o agente só use meus atributos quando houver consentimento vigente **para que** a IA respeite as mesmas regras que um verificador humano.

#### Critérios de Aceitação

[ ] A ferramenta `solicitar_atributo(nome, finalidade)` deve consultar o `ConsentRegistry` antes de liberar qualquer valor.
[ ] Sem consentimento vigente, a ferramenta deve negar e o agente deve informar que precisa de autorização.
[ ] O agente deve receber apenas o mínimo necessário (ex.: faixa em vez de valor exato).

---

### US15 - Processamento Local da IA

**Como** titular focado em privacidade, **quero** que toda a inferência ocorra na minha máquina **para que** meus textos nunca sejam enviados a APIs de terceiros.

#### Critérios de Aceitação

[ ] O LLM (`llama3:8b`) deve ser servido localmente via Ollama em `localhost:11434`.
[ ] O fluxo do agente não deve realizar requisições HTTP a APIs externas de IA.

---

### US16 - Atendimento com Base de Conhecimento Pública (RAG)

**Como** titular, **quero** perguntar sobre produtos e regras de crédito **para que** eu receba respostas fundamentadas sem que meus dados sejam usados para treinar ou alimentar a base.

#### Critérios de Aceitação

[ ] O ChromaDB deve indexar apenas documentos públicos (produtos, política de crédito, FAQ).
[ ] Nenhum dado pessoal do titular deve ser indexado ou persistido na base vetorial.

---

### US17 - Nenhum Dado Pessoal na Cadeia (Proteção)

**Como** titular, **quero** que meus dados pessoais nunca sejam gravados na blockchain **para que** eu possa exercer meu direito de eliminação (LGPD, Art. 18) e a imutabilidade não me prejudique.

#### Critérios de Aceitação

[ ] Os contratos devem armazenar apenas DIDs, hashes, validades e flags de status.
[ ] Um teste automatizado deve varrer eventos e *storage* e confirmar a ausência de dados pessoais.
[ ] A eliminação de dados deve ser feita localmente, na carteira, sem depender de alteração na cadeia.

---

### US18 - Transparência e Interoperabilidade

**Como** pesquisador ou integrador, **quero** código aberto e formatos padronizados **para que** eu possa auditar o sistema e reaproveitar a identidade em outros serviços.

#### Critérios de Aceitação

[ ] O repositório deve ser público, com documentação e testes.
[ ] Credenciais e DIDs devem seguir os padrões W3C VC e `did:ethr`.
[ ] Não devem existir componentes proprietários ou serviços pagos obrigatórios.

---

### US19 - Experimento de Vazamento de PII

**Como** pesquisador, **quero** medir quanta PII chega ao prompt com e sem o pipeline de minimização **para que** o TCC tenha evidência quantitativa do ganho de privacidade.

#### Critérios de Aceitação

[ ] O experimento deve usar dados sintéticos (Faker) com CPFs válidos, sem nenhum dado real.
[ ] Devem ser comparados dois cenários: prompt direto ao LLM e prompt após o pipeline.
[ ] Os resultados (taxa de PII em claro no prompt, falsos negativos por tipo de PII) devem ser reproduzíveis por notebook (Papermill).
