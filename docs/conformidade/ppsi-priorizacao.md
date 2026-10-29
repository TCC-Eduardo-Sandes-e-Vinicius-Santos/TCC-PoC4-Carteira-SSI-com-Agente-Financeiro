# Priorização das Medidas do PPSI 2.0 e Metas de iPriv (Privacidade por Design)

**Versão:** 0.2 | **Revisão:** 2026-10-22

## Introdução

<div align="justify">&emsp;&emsp;
Este documento define, <strong>antes da implementação</strong>, quais medidas de privacidade do PPSI 2.0 (Controles 19 a 25) serão avaliadas na PoC4, qual a ação de projeto que atende cada uma, qual evidência sustentará o Nível de Implementação da Medida (NIM) e qual a meta de NIM. O objetivo é que o índice <em>iPriv</em> resulte de decisões de projeto (<em>privacy by design</em>), e não de documentação produzida depois do código. A seleção segue o mesmo critério das PoC2 e PoC3, de modo que os três índices sejam comparáveis.
</div>

> **Regra de ouro:** as metas abaixo são intenções de projeto, não notas. O NIM final será atribuído por inspeção do que existir no repositório. Documento sem implementação correspondente (ex.: aviso de privacidade que a carteira não exibe) não sustenta NIM alto.

---

## 1. Critério de Seleção

Mantém-se o critério adotado em PoCs anteriores, ou seja, as medidas são selecionadas considerando a **aplicabilidade estrutural ao escopo da PoC**, priorizando medidas cujo objeto é o comportamento técnico e o fluxo de dados do sistema, verificáveis por inspeção do código-fonte, da arquitetura e da documentação. As medidas cujo objeto pressupõe estrutura organizacional multiusuário (autoria única, execução local) são excluídas. A adaptação terminológica "órgão" -> "PoC4" também é mantida.

**Controles excluídos integralmente:**

| Controle                                            | Motivo                                                                                                                                                                |
| --------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 21 - Encarregado e direitos dos titulares           | Não há Encarregado formal. Os direitos dos titulares são atendidos **diretamente por software** (carteira) e avaliados nas medidas 25.4 e 25.5                        |
| 22 - Contratos, acordos e instrumentos congêneres   | Não há operadores terceiros contratados                                                                                                                               |
| 24 - Compartilhamento e transferência internacional | Sem transferência internacional; o verificador (fintech) é um ator simulado no mesmo ambiente local, sem contrato ou operador externo (ver "Ponto de decisão" abaixo) |

**Medidas excluídas dos controles restantes:** 19.1, 20.2, 20.3, 20.4 e 25.10 (natureza organizacional/processual) e 23.4 (estudos em saúde pública).

**Resultado:** 19 medidas, as mesmas da PoC2 (que inclui a 23.5 por haver *gate* de maioridade) e uma a mais que a PoC3.

| Controle | Medidas avaliadas                                    | Qtde |
| -------- | ---------------------------------------------------- | ---- |
| 19       | 19.2, 19.3, 19.4                                     | 3    |
| 20       | 20.1                                                 | 1    |
| 23       | 23.1, 23.2, 23.3, 23.5, 23.6, 23.7                   | 6    |
| 25       | 25.1, 25.2, 25.3, 25.4, 25.5, 25.6, 25.7, 25.8, 25.9 | 9    |

---

## 2. Rubrica Interna de NIM

A IN SGD/MGI nº 4/2026 define a escala de cinco níveis (0,00; 0,25; 0,50; 0,75; 1,00), com 0,00 = não adotada e 1,00 = implementação otimizada (mais de 80% de completude e monitoramento contínuo). Para reduzir subjetividade na autoavaliação, este projeto adota a rubrica abaixo para os níveis intermediários, **uma interpretação nossa a ser conferida com o texto da IN**:

| NIM  | Critério de evidência                                                                                     |
| ---- | --------------------------------------------------------------------------------------------------------- |
| 0,00 | Nenhum artefato ou mecanismo                                                                              |
| 0,25 | Intenção ou análise parcial documentada, sem mecanismo correspondente                                     |
| 0,50 | Artefato ou mecanismo parcial (cobre menos da metade dos elementos exigidos pela medida)                  |
| 0,75 | Artefato completo **e** mecanismo implementado e testado, com lacunas pontuais declaradas                 |
| 1,00 | Como 0,75, sem lacunas relevantes, **e** verificação contínua (teste em CI, revisão periódica registrada) |

---

## 3. Priorização e Plano por Medida

**Prioridade:** P1 = maior ganho esperado sobre PoC2/PoC3 (lacunas críticas); P2 = ganho moderado; P3 = já forte, apenas preservar.

| Medida                               | Linha de base (PoC2 / PoC3) | Ação de projeto na PoC4                                                                                                                                                                                                                   | Evidência                                                                                    | Meta                                         | Prior. |
| ------------------------------------ | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- | -------------------------------------------- | ------ |
| **20.1** Gestão de incidentes        | 0,00 / 0,25                 | Plano documentado (funções, fases, comunicação à ANPD e titulares, registro de 5 anos) + módulo `incident/` que executa a contenção técnica (revogar, desativar, rotacionar) + simulação em teste                                         | `gestao-de-incidentes.md`, `src/ssi_poc4/incident/`, `tests/conformidade/test_simulacao_incidente.py` | 0,75                                         | **P1** |
| **23.3** RIPD                        | 0,25 / 0,25                 | RIPD com a estrutura mínima do art. 38, parágrafo único (tipos de dados, metodologia, segurança, análise de riscos e salvaguardas)                                                                                                        | `ripd.md`                                                                                    | 0,75                                         | **P1** |
| **23.7** Término e eliminação        | 0,50 / 0,00                 | Eliminação da identidade pelo titular (US20), expurgo automático por expiração (US25), política de retenção, comprovante de eliminação                                                                                                    | `retencao-eliminacao-e-direitos-do-titular.md`, `src/ssi_poc4/privacy/`, testes                       | 0,75                                         | **P1** |
| **19.2** Fluxo dos dados             | 0,50 / 0,50                 | Registro formal das operações com fluxo, fonte, finalidade, hipótese, retenção e software, por operação                                                                                                                                   | `registro-de-operacoes.md` + `.yaml`                                                         | 0,75                                         | **P1** |
| **19.4** Tipos de dados e titulares  | 0,50 / 0,50                 | Inventário de dados com natureza, classificação, categorias de titulares e indicação de vulneráveis                                                                                                                                       | `registro-de-operacoes.md` + `.yaml`; teste de consistência com o esquema                    | 0,75                                         | **P1** |
| **25.6** Transparência               | 0,50 / 1,00                 | Aviso de privacidade formal (art. 9 da LGPD), exibido na carteira antes do primeiro consentimento e registrado (versão) no recibo                                                                                                         | `aviso-de-privacidade.md`, tela da carteira, teste                                           | 1,00                                         | **P1** |
| **25.5** Qualidade dos dados         | 0,50 / 0,00                 | Retificação por **reemissão**: banco corrige, revoga o hash anterior e emite nova credencial; validações automáticas (CPF, enums, datas)                                                                                                  | US21, `src/ssi_poc4/credentials/`, testes                                                             | 0,75                                         | **P1** |
| **25.8** Prevenção de danos          | 0,50 / 0,50                 | RIPD, modelo de ameaças e *privacy by design* documentados e ligados a testes; módulo de incidentes como mitigação                                                                                                                        | `ripd.md`, `arquitetura.md`, testes                                                          | 0,75                                         | P2     |
| **23.6** Anonimização                | 0,50 / 0,75                 | Honestidade técnica: SSI usa pseudônimos persistentes. Mitigar correlação com hashes com sal nos registros de auditoria, emissor que **descarta os sais** após a entrega e minimização de metadados. A anonimização plena não é atingível | RIPD (risco R02), `AuditLog`, teste                                                          | 0,75                                         | P2     |
| **25.4** Livre acesso                | 1,00 / 0,50                 | Tela "Meus dados": todos os atributos, recibos, histórico, **forma e duração** de cada tratamento; exportação completa gratuita                                                                                                           | US24, teste de exportação                                                                    | 1,00                                         | P2     |
| **25.9** Não discriminação           | 0,75 / 0,75                 | O agente **não decide** crédito (política); auditoria ativa da taxa de detecção de PII por formato e contexto no experimento (US27)                                                                                                       | Notebook, `aviso-de-privacidade.md`                                                          | 0,75                                         | P2     |
| **23.5** Crianças e adolescentes     | 0,75 / n.a.                 | Credencial KYC só é emitida a maiores de 18 (predicado verificado na emissão); decisão documentada no RIPD                                                                                                                                | US22, teste                                                                                  | 0,75                                         | P2     |
| **23.2** Bases legais                | 0,75 / 0,75                 | Análise de base legal por operação (art. 7º) registrada no registro de operações; consentimento imposto tecnicamente                                                                                                                      | `registro-de-operacoes.md`, testes de consentimento                                          | 0,75                                         | P2     |
| **19.3** Agentes e compartilhamentos | 0,50 / 1,00                 | Declarar agentes, ausência de operadores externos, de transferência internacional e a abrangência                                                                                                                                         | `registro-de-operacoes.md`                                                                   | 1,00                                         | P3     |
| **23.1** Finalidade                  | 0,75 / 1,00                 | Finalidade por operação e vinculação técnica ao consentimento                                                                                                                                                                             | Registro de operações, testes                                                                | 1,00                                         | P3     |
| **25.1** Finalidade informada        | 0,75 / 0,75                 | Finalidade exibida no pedido de consentimento e no aviso formal                                                                                                                                                                           | UI + aviso                                                                                   | 1,00                                         | P3     |
| **25.2** Compatibilidade             | 1,00 / 1,00                 | Vinculação finalidade-consentimento verificada em `ConsentRegistry` e na ferramenta do agente                                                                                                                                             | Testes de negação por finalidade                                                             | 1,00                                         | P3     |
| **25.3** Necessidade                 | 1,00 / 1,00                 | Predicados, faixas e tokens; ferramenta devolve o mínimo                                                                                                                                                                                  | Testes de minimização                                                                        | 1,00                                         | P3     |
| **25.7** Segurança                   | 1,00 / 1,00                 | AES-256-GCM, scrypt, TOTP, secp256k1; **CI com `pip-audit` e `bandit`** como verificação contínua. TLS fica como lacuna declarada da demonstração local                                                                                   | Testes + CI                                                                                  | 1,00 (0,75 se o CI de segurança não existir) | P3     |

---

## 4. Projeção do iPriv

Cálculo conforme as Equações do capítulo de métricas (média simples das medidas por controle e, depois, dos quatro controles):

| Controle  | PoC2 (observado) | Piso (docs prontos, evidência parcial) | Meta     |
| --------- | ---------------- | -------------------------------------- | -------- |
| 19        | 0,50             | 0,67                                   | 0,83     |
| 20        | 0,00             | 0,50                                   | 0,75     |
| 23        | 0,58             | 0,63                                   | 0,79     |
| 25        | 0,78             | 0,72                                   | 0,92     |
| **iPriv** | **0,47**         | **0,63**                               | **0,82** |

Como referência, a PoC3 obteve 0,55. A diferença entre o piso e a meta está em **evidência**: testes automatizados, CI de verificação contínua e consistência entre registro de operações e código.

---

## 5. Ordem de Execução

| Quando           | Entrega                                                                                                                      | Medidas beneficiadas         |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------- | ---------------------------- |
| Antes do Épico 1 | Congelar este documento; criar `registro-de-operacoes`, `ripd` e `aviso-de-privacidade` (versões 0.1)                        | 19.x, 23.2, 23.3, 25.1, 25.6 |
| Épico 1          | Eliminação da identidade (US20)                                                                                              | 23.7                         |
| Épico 2          | Retificação por reemissão (US21), gate de maioridade (US22)                                                                  | 25.5, 23.5                   |
| Épico 3          | Aviso na UI (US23), "Meus dados" e exportação (US24), expurgo (US25), módulo de incidentes (US26), CI de conformidade (US28) | 25.4, 23.7, 20.1, 25.6, 25.7 |
| Épico 4          | Auditoria de não discriminação (US27)                                                                                        | 25.9                         |
| Fim              | Reler documentos contra o que foi implementado, ajustar versões e só então atribuir NIMs                                     | todas                        |
