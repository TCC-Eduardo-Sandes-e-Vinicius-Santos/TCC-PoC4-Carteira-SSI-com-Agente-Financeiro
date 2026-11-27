# Relatório de Impacto à Proteção de Dados Pessoais (RIPD)

**Versão:** 0.3 | **Revisão:** 2026-10-27 | **Medidas PPSI:** 23.3, 25.8 (apoia 20.1, 23.5, 23.6, 25.9)

<div align="justify">&emsp;&emsp;
Este RIPD segue o conteúdo mínimo previsto no art. 38, parágrafo único, da LGPD, conforme a medida 23.3 do PPSI 2.0: descrição dos tipos de dados coletados, metodologia de coleta e armazenamento, medidas para garantir a segurança das informações e análise do controlador quanto aos riscos e às salvaguardas. O controlador e os titulares são <strong>simulados</strong> e os dados são sintéticos; o documento é um exercício técnico e <strong>não substitui parecer jurídico</strong>.
</div>

---

## 1. Identificação

| Campo                        | Valor                                                                          |
| ---------------------------- | ------------------------------------------------------------------------------ |
| Sistema                      | PoC4 - Carteira SSI com Agente Financeiro                                      |
| Controladores (simulados)    | Banco (emissor) e Fintech (verificador)                                        |
| Titular                      | Cliente do banco, usuário da carteira                                          |
| Operadores                   | Nenhum                                                                         |
| Responsáveis pela elaboração | Autores do repositório                                                         |
| Encarregado                  | Inexistente na PoC; contato de privacidade simulado (ver aviso de privacidade) |
| Operações cobertas           | OP-01 a OP-08 do `registro-de-operacoes.md`                                    |

## 2. Necessidade do RIPD

Elaborou-se o RIPD porque o tratamento reúne fatores que a própria orientação do PPSI cita como de maior risco: **dados financeiros** (renda, score, restrição cadastral), **uso de novas tecnologias** (blockchain e LLM), **possibilidade de perfilagem** (score) e **identificadores persistentes** (DID). Não há dados pessoais sensíveis (art. 5º, II), dados de crianças e adolescentes, nem tratamento em larga escala.

## 3. Descrição do Tratamento

Resumo (detalhes em `registro-de-operacoes.md` e `arquitetura.md`): o titular cria identidade local; o banco emite credencial com divulgação seletiva; o titular consente, por finalidade e prazo, a apresentação de atributos a uma fintech; um agente de IA local atende o titular sem receber dados pessoais em claro. A cadeia registra apenas DIDs, hashes e status.

## 4. Tipos de Dados Coletados

Ver o inventário completo na seção 2 do `registro-de-operacoes.md`. Em síntese: dados cadastrais (nome, CPF, data de nascimento, predicado de maioridade), financeiros (faixa de renda, restrição cadastral, faixa de score), de autenticação (chave privada, segredo TOTP) e técnicos (DID e hashes). **Nenhum dado sensível** nos termos do art. 5º, II.

## 5. Metodologia de Coleta e Armazenamento

| Etapa               | Método                                                                                           | Armazenamento                                          |
| ------------------- | ------------------------------------------------------------------------------------------------ | ------------------------------------------------------ |
| Cadastro do titular | Dados sintéticos gerados com Faker no banco simulado                                             | Base do banco simulado                                 |
| Emissão             | *Disclosures* `{salt, nome, valor}` entregues ao titular; banco assina hashes e descarta os sais | Carteira local cifrada (AES-256-GCM, chave por scrypt) |
| Consentimento       | Recibo assinado com a chave do titular                                                           | Local; hash na cadeia                                  |
| Apresentação        | Somente atributos consentidos, com *challenge* assinado                                          | Verificador, até o fim do consentimento                |
| Agente de IA        | Detecção de PII e tokenização antes do prompt                                                    | *Vault* cifrado, apenas na sessão                      |
| Auditoria           | Hash do evento na cadeia; detalhe local                                                          | Cadeia (hash); carteira (detalhe)                      |

## 6. Medidas de Segurança

AES-256-GCM e scrypt para a carteira e o *vault*; secp256k1 para chaves e assinaturas; MFA (senha + TOTP, este como controle de interface, sem efeito contra cópia do arquivo); recuperação social de chave com limiar de guardiões e *timelock* nas operações do dono; revogação de credenciais e consentimentos na cadeia; *challenge* contra *replay*; dados pessoais fora da cadeia; LLM e RAG locais; módulo de resposta a incidentes (`gestao-de-incidentes.md`); CI com testes de propriedades, `pip-audit` e `bandit`. **Lacuna declarada:** a demonstração roda sem TLS, em ambiente local isolado.

## 7. Análise de Riscos e Salvaguardas

**Escala:** probabilidade (P) e impacto (I) de 1 a 3; nível = P × I (1-2 baixo, 3-4 médio, 6-9 alto).

| ID  | Risco                                                                    | P   | I   | Nível     | Salvaguarda                                                                                                      | Residual                         |
| --- | ------------------------------------------------------------------------ | --- | --- | --------- | ---------------------------------------------------------------------------------------------------------------- | -------------------------------- |
| R01 | Perda ou roubo da chave privada do titular                               | 2   | 3   | Alto (6)  | Recuperação social com limiar; operações do dono com *timelock* e veto dos guardiões; recuperação que o dono não cancela; desativação do DID; plano de incidentes | Médio (conluio de guardiões)     |
| R02 | Correlação de atividades pelo DID persistente, por hashes e pelo remetente e horário das transações na cadeia | 3   | 2   | Alto (6)  | Dados pessoais fora da cadeia, hashes com sal, emissor descarta sais, minimização de metadados; consentimento e auditoria enviados por *relayer* (verificador) com autorização EIP-712, sem o endereço do titular como remetente | Médio (limite estrutural da SSI; operações do `DIDRegistry` ainda partem do titular) |
| R03 | PII em claro chega ao LLM por falso negativo da detecção                 | 2   | 2   | Médio (4) | Detecção determinística + validação de dígito verificador, tokenização (inclusive do nome), revisão do prompt inteiro antes de cada chamada, LLM local, medição no experimento (US19: 0% nos formatos realistas; escritas ofuscadas não detectadas) | Baixo                            |
| R04 | Injeção de prompt induz o agente a contornar o consentimento             | 2   | 3   | Alto (6)  | Verificação do consentimento **na ferramenta**, fora do LLM; negação por padrão; teste de injeção (`tests/epico4/test_agente_consentimento.py`) | Baixo                            |
| R05 | Verificador retém dados além do consentimento                            | 2   | 2   | Médio (4) | Validade do consentimento e expurgo no verificador simulado; auditoria                                           | Médio (controle fora do titular) |
| R06 | Roubo do arquivo da carteira                                             | 2   | 3   | Alto (6)  | AES-256-GCM; scrypt com parâmetros fortes; política mínima de senha. O TOTP **não** mitiga: o ataque é offline, contra a senha | Médio (depende da força da senha) |
| R07 | Imutabilidade da cadeia impede eliminação                                | 3   | 2   | Alto (6)  | Nada pessoal on-chain; sais destruídos na eliminação tornam hashes não correlacionáveis                          | Baixo                            |
| R08 | Dado incorreto no cadastro gera decisão injusta ao titular               | 2   | 3   | Alto (6)  | Retificação por reemissão (US21), validações automáticas, acesso do titular aos atributos (US24)                 | Baixo                            |
| R09 | Viés: detecção de PII ou atendimento varia por formato, nome ou contexto | 2   | 2   | Médio (4) | Agente não decide crédito (aviso, prompt e filtro no código); auditoria ativa por formato e origem do nome (US27, `auditoria-nao-discriminacao.md`), com lacunas tratadas | Baixo                            |
| R10 | Titular menor de idade recebe credencial                                 | 1   | 3   | Médio (3) | Emissão só se `maior_de_18`; teste de recusa (US22)                                                              | Baixo                            |
| R11 | Lista pública de guardiões revela relações sociais                       | 2   | 1   | Baixo (2) | Endereços pseudônimos; limitação documentada                                                                     | Baixo                            |
| R12 | Incidente ocorre sem resposta estruturada                                | 2   | 3   | Alto (6)  | Plano e módulo de incidentes, simulação em teste (US26)                                                          | Baixo                            |
| R13 | Comunicação sem TLS na demonstração                                      | 1   | 2   | Baixo (2) | Ambiente local isolado; TLS obrigatório fora da demonstração                                                     | Baixo                            |

## 8. Consulta às Partes Interessadas

Não realizada: não há titulares reais. Para uso real, seria necessário ouvir titulares, o Encarregado, as áreas jurídica e de segurança.

## 9. Conclusão

Com as salvaguardas previstas, os riscos residuais ficam entre baixo e médio. Os riscos que permanecem médios são R01 (conluio da maioria dos guardiões, premissa de toda recuperação por limiar), R02 (identificador persistente próprio da SSI), R05 (o controle sobre o verificador está fora do alcance técnico do titular) e R06 (a proteção do arquivo copiado depende só da força da senha). Recomenda-se prosseguir, **condicionado** à implementação e à verificação por teste das salvaguardas de R01, R04, R07, R08 e R12.

## 10. Revisão e Histórico

**Gatilhos de revisão:** mudança no esquema da credencial, nos contratos, no fluxo do agente, nova finalidade, incidente (simulado ou real), conclusão de cada épico.

| Versão | Data                   | Alteração                                |
| ------ | ---------------------- | ---------------------------------------- |
| 0.1    | A preencher na emissão | Versão inicial, anterior à implementação |
| 0.2    | 2026-10-22             | Revisão após os Épicos 1 a 3: salvaguardas de R07, R08, R10 e R12 implementadas e testadas |
