# Registro das Operações de Tratamento de Dados Pessoais

**Versão:** 0.3 | **Revisão:** 2026-10-27 | **Medidas PPSI:** 19.2, 19.3, 19.4 (apoia 23.1, 23.2, 25.1)

<div align="justify">&emsp;&emsp;
Este registro descreve cada operação de tratamento de dados pessoais da PoC4, da coleta ao descarte, conforme o art. 37 da LGPD e o Controle 19 do PPSI 2.0. Os papéis de controlador e de titular são <strong>simulados</strong>: não há controlador real nem titulares reais, e todos os dados são sintéticos (Faker). A versão legível por máquina está em <code>registro-de-operacoes.yaml</code> e é verificada por teste contra o esquema da credencial e os contratos (US28).
</div>

---

## 1. Agentes de Tratamento, Compartilhamentos e Abrangência (19.3)

| Item                                 | Descrição                                                                                                                                                                                       |
| ------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Titular**                          | Cliente do banco, dono da carteira. Os dados da carteira ficam sob controle exclusivo dele, em seu dispositivo                                                                                  |
| **Controlador (simulado) - Banco**   | Emite a credencial a partir do próprio cadastro (KYC)                                                                                                                                           |
| **Controlador (simulado) - Fintech** | Recebe atributos consentidos para uma finalidade e prazo                                                                                                                                        |
| **Operadores**                       | **Nenhum.** O LLM (`llama3.1:8b` via Ollama), o ChromaDB e o nó Ethereum rodam localmente, sem prestador terceiro                                                                                 |
| **Contratos/instrumentos**           | Não aplicável (sem operadores nem agentes externos)                                                                                                                                             |
| **Compartilhamentos**                | Único fluxo: titular → fintech, com recibo de consentimento assinado, finalidade e validade. Não há compartilhamento com terceiros                                                              |
| **Transferência internacional**      | **Nenhuma.** Nenhuma chamada a API externa; Ollama local, em rede Docker interna sem saída para a internet                                                                                                                         |
| **Abrangência geográfica**           | Ambiente local de desenvolvimento (host e rede Docker), sem tráfego para fora da máquina/rede local                                                                                             |
| **Nota sobre a carteira**            | Tratamento feito pela própria pessoa natural, em seu dispositivo, para uso particular; a LGPD (art. 4º, I) pode afastar sua aplicação. Por prudência, a PoC o trata como se a LGPD se aplicasse |

---

## 2. Inventário de Dados e Titulares (19.4)

| Dado                                | Classe                                 | Natureza (LGPD, art. 5º) | Onde fica                                  | Revelado ao verificador?                   |
| ----------------------------------- | -------------------------------------- | ------------------------ | ------------------------------------------ | ------------------------------------------ |
| `nome_completo`                     | Cadastral                              | Pessoal                  | Cadastro do banco; carteira (*disclosure*) | Só se consentido                           |
| `cpf`                               | Cadastral                              | Pessoal                  | Idem                                       | Só se consentido                           |
| `data_nascimento`                   | Cadastral                              | Pessoal                  | Idem                                       | Praticamente nunca (usa-se `maior_de_18`)  |
| `maior_de_18`                       | Cadastral (predicado)                  | Pessoal                  | Idem                                       | Sim, se consentido                         |
| `renda_faixa`                       | Financeiro                             | Pessoal                  | Idem                                       | Só se consentido                           |
| `restricao_cadastral`               | Financeiro                             | Pessoal                  | Idem                                       | Só se consentido                           |
| `score_faixa`                       | Financeiro (risco elevado, perfilagem) | Pessoal                  | Idem                                       | Só se consentido                           |
| Chave privada, senha, segredo TOTP  | Autenticação                           | Pessoal                  | Somente carteira, cifrados                 | Nunca                                      |
| DID (endereço `did:ethr`)           | Identificador                          | Pessoal (pseudônimo)     | Carteira e cadeia                          | Sim (identifica o titular na apresentação) |
| Hashes (credencial, recibo, evento) | Técnico                                | Pseudônimo               | Cadeia                                     | Público                                    |
| Texto livre ao agente               | Conteúdo livre                         | Pode conter PII          | Memória da sessão; tokens no *vault*       | Nunca em claro ao LLM                      |

**Dados pessoais sensíveis (art. 5º, II):** **nenhum** é tratado. Biometria, saúde e demais categorias foram excluídas do escopo. `score_faixa` e `renda_faixa` são dados financeiros de risco elevado, **mas não sensíveis** no sentido legal.

**Categorias de titulares:** clientes de instituição financeira, **maiores de 18 anos** (menores são excluídos por projeto, US22). **Vulneráveis:** crianças e adolescentes não são tratados; idosos podem ser titulares sem tratamento diferenciado, pois a idade exata não é divulgada.

---

## 3. Operações

Cada operação indica: fonte, finalidade e hipótese legal (análise simulada, a validar com orientação jurídica), dados, soluções de software, retenção e descarte.

### OP-01 - Criação da identidade e da carteira

- **Fonte:** o próprio titular (geração local de chaves).
- **Finalidade:** permitir ao titular existir digitalmente e controlar suas credenciais, sem terceiros.
- **Hipótese legal:** não aplicável (uso particular, art. 4º, I); tratada por prudência como consentimento do titular (art. 7º, I).
- **Dados:** chave privada, endereço/DID, senha (derivação), segredo TOTP.
- **Software:** `eth-account`, `cryptography` (scrypt, AES-GCM), `pyotp`.
- **Fluxo:** geração → cifra do arquivo com chave derivada da senha → uso → eventual exportação cifrada ou eliminação.
- **Retenção:** enquanto a identidade existir. **Descarte:** eliminação pelo titular (US20): zeragem do arquivo, remoção de *disclosures* e do *vault*, desativação do DID na cadeia.

### OP-02 - Emissão da credencial KYC

- **Fonte:** cadastro sintético do banco (Faker).
- **Finalidade:** emitir ao titular uma credencial verificável reutilizável para processos de conheça seu cliente.
- **Hipótese legal (simulada):** cumprimento de obrigação legal/regulatória (art. 7º, II) e execução de contrato (art. 7º, V) pelo banco.
- **Dados:** todos os atributos da seção 2; predicados calculados na emissão.
- **Software:** `credentials/issuer.py`, `eth-account`, `web3.py`.
- **Fluxo:** o banco gera sais, calcula hashes, assina a lista de hashes, entrega as *disclosures* ao titular, **descarta os sais** e ancora o hash da credencial.
- **Retenção:** validade da credencial (12 meses); cadastro do banco fora do escopo. **Descarte:** revogação em `CredentialStatus`; o hash permanece na cadeia e não é reversível sem os sais, que só o titular detém.

### OP-03 - Consentimento

- **Fonte:** o titular, ao aprovar um pedido do verificador.
- **Finalidade:** autorizar o compartilhamento de atributos específicos, para uma finalidade, a um verificador, por prazo determinado.
- **Hipótese legal:** consentimento (art. 7º, I).
- **Dados:** DID do titular e do verificador, nomes dos atributos, finalidade, validade, nonce, versão do aviso de privacidade, assinatura.
- **Software:** `consent/`, `ConsentRegistry`. A transação é enviada pelo verificador (*relayer*) com a autorização do titular assinada (EIP-712), sem o endereço do titular como remetente.
- **Retenção:** recibo local por 12 meses após expirar (configurável), hash na cadeia permanente. **Descarte:** revogação registrada na cadeia; expurgo local após o prazo (US25).

### OP-04 - Apresentação e verificação pela fintech

- **Fonte:** carteira do titular.
- **Finalidade:** análise de crédito (exemplo), limitada ao que foi consentido.
- **Hipótese legal:** consentimento (art. 7º, I) e, em hipótese complementar, proteção do crédito (art. 7º, X), a validar.
- **Dados:** *disclosures* consentidas, assinatura do titular sobre o *challenge*, credencial assinada.
- **Software:** `credentials/verifier.py`, `web3.py`.
- **Retenção no verificador:** até o fim da validade do consentimento (ex.: 30 dias), depois expurgo automático. **Descarte:** rotina de expurgo do verificador simulado (US25).

### OP-05 - Auditoria de acessos

- **Fonte:** eventos de acesso gerados pela carteira e pelo agente.
- **Finalidade:** rastreabilidade e prestação de contas ao titular e ao auditor.
- **Hipótese legal:** cumprimento de obrigação de segurança/prestação de contas (art. 6º, X) e legítimo interesse de segurança (a validar).
- **Dados:** hash do evento (cadeia); detalhe local (verificador, finalidade, data, atributos acessados).
- **Retenção:** detalhe local por 12 meses (configurável); hash permanente. **Descarte:** expurgo local; a cadeia não contém o detalhe.

### OP-06 - Atendimento pelo agente de IA

- **Fonte:** texto digitado pelo titular; base de conhecimento pública (RAG).
- **Finalidade:** atender o titular sobre produtos e regras de crédito, usando seus atributos apenas com consentimento.
- **Hipótese legal:** consentimento (art. 7º, I) para uso de atributos; sem decisão automatizada de crédito.
- **Dados:** texto livre (pode conter PII), tokens, *vault* local (AES-256-GCM, chave de sessão), atributos na forma mínima devolvidos pela ferramenta (`maior_de_18` e `restricao_cadastral` como sim/não, `renda_faixa` e `score_faixa` como faixa, `cpf` e `nome_completo` só como token; `data_nascimento` nunca).
- **Software:** LangChain, Ollama (`llama3.1:8b`), ChromaDB, `agent/pii_detector.py`, `agent/token_vault.py`, `agent/tools.py`, `agent/rag.py`, `agent/agente.py`.
- **Fluxo:** detecção de PII (inclusive o nome após uma apresentação) → tokenização → prompt tokenizado + RAG (só documentos públicos) → revisão do prompt inteiro → LLM → eventual `solicitar_atributo` (checa o `ConsentRegistry` a cada uso) → bloqueio de decisão de crédito → resposta → detokenização local, só na exibição. Cada consulta a atributo gera evento no histórico local, sem o valor.
- **Retenção:** histórico **não persistido** por padrão; *vault* expira ao fim da sessão. **Descarte:** encerramento da sessão.

### OP-07 - Experimento de vazamento e auditoria de não discriminação

- **Fonte:** dados sintéticos (Faker) com CPFs válidos.
- **Finalidade:** medir a PII que chega ao prompt com e sem o pipeline e a taxa de detecção por formato.
- **Hipótese legal:** não aplicável (nenhum titular real).
- **Retenção:** resultados agregados nos *notebooks*. **Descarte:** nenhum dado real a descartar.

### OP-08 - Exercício de direitos (retificação, exportação, eliminação)

- **Fonte:** solicitação do titular na carteira.
- **Finalidade:** atender aos direitos do art. 18 da LGPD diretamente por software.
- **Dados:** os mesmos atributos e recibos; comprovante de eliminação (sem dado pessoal).
- **Software:** `privacy/`, `credentials/issuer.py`.
- **Retenção:** comprovante de eliminação conservado como evidência (hash e data, sem dado pessoal).

---

## 4. O que é Gravado na Cadeia

Somente DIDs (pseudônimos), hashes, validades e flags de status. **Nenhum atributo, nome, CPF ou valor.** Essa propriedade é verificada por teste (US17).

## 5. Manutenção do Registro

- **Responsável:** autores do repositório.
- **Periodicidade:** a cada épico concluído e a cada mudança em esquema de credencial, contrato ou fluxo.
- **Controle de versão:** Git. Alterações no esquema da credencial que não estejam refletidas em `registro-de-operacoes.yaml` fazem o teste de consistência falhar em CI.
- **Limite:** como controlador e titulares são simulados, este registro vale como exercício técnico e não como registro regulatório.
