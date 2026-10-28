# Plano de Gestão de Incidentes com Dados Pessoais

**Versão:** 0.2 | **Revisão:** 2026-10-22 | **Medida PPSI:** 20.1 (apoia 25.7, 25.8)

<div align="justify">&emsp;&emsp;
Este plano estabelece o processo de gestão de incidentes com dados pessoais da PoC4, nos termos da medida 20.1 do PPSI 2.0: ações de tratamento, plano de resposta e remediação, funções e responsabilidades, registro do incidente e comunicação à ANPD e aos titulares (LGPD, art. 48, e Resolução CD/ANPD nº 15/2024). Os papéis são <strong>simulados</strong>; o plano é exercitado por simulação automatizada (US26) e <strong>não substitui parecer jurídico</strong>.
</div>

---

## 1. Definição e Escopo

Incidente de segurança com dados pessoais: evento adverso **confirmado** que viole a confidencialidade, a integridade, a disponibilidade ou a autenticidade de dados pessoais. O escopo cobre carteira, emissor, verificador, agente de IA, contratos e nó local.

## 2. Funções e Responsabilidades

| Função                     | Responsabilidade                                                 | Quem (simulado)                                       |
| -------------------------- | ---------------------------------------------------------------- | ----------------------------------------------------- |
| Responsável pelo incidente | Decide classificação, contenção e comunicação; mantém o registro | Autor 1                                               |
| Líder técnico              | Executa contenção, erradicação e recuperação                     | Autor 2                                               |
| Contato de privacidade     | Redige e envia as comunicações; recebe solicitações do titular   | Autor 1 (substitui o Encarregado, inexistente na PoC) |
| Revisor                    | Revisa o plano e o pós-incidente                                 | Orientador (ou outro autor)                           |

## 3. Detecção e Triagem

**Fontes de detecção:** eventos anômalos no `AuditLog`; falhas do verificador (assinatura, revogação, *challenge*); alertas do `bandit`/`pip-audit` em CI; relato do titular; falha de teste de propriedade de privacidade (ex.: PII em claro no prompt).

**Classificação de gravidade** (o incidente é de comunicação obrigatória quando puder acarretar risco ou dano relevante aos titulares; conferir os critérios do art. 4º da Resolução CD/ANPD nº 15/2024):

| Gravidade | Critério na PoC                                                                                          | Ação                                           |
| --------- | -------------------------------------------------------------------------------------------------------- | ---------------------------------------------- |
| Baixa     | Sem dado pessoal exposto; falha contida                                                                  | Registrar, corrigir                            |
| Média     | Exposição limitada de pseudônimos ou tentativa de acesso negada                                          | Registrar, avaliar comunicação                 |
| Alta      | Exposição de atributos financeiros, de chave privada ou de dados de autenticação, ou de muitos titulares | Registrar, **comunicar**, conter imediatamente |

## 4. Cenários e Respostas Técnicas

| Cenário                                         | Contenção técnica (módulo `incident/`)                                                                                                                                | Recuperação                                                |
| ----------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| C1 - Chave do titular comprometida              | Guardiões vetam operações do dono pendentes (possivelmente do atacante) e agendam a recuperação, que bloqueia o dono até ser executada; revogar consentimentos vigentes; reemitir credencial ao novo dono e revogar a anterior | Nova chave, nova credencial, novo aceite de consentimentos |
| C2 - Arquivo da carteira roubado                | Tratar como C1: a cifra e o scrypt atrasam o atacante, mas o TOTP não protege o arquivo copiado (ataque offline contra a senha); agendar a troca de dono imediatamente | Idem                                                       |
| C3 - Verificador retém ou vaza *disclosures*    | Revogar o consentimento; notificar o titular; bloquear o verificador no `IssuerRegistry`/lista de verificadores                                                       | Titular decide nova apresentação                           |
| C4 - Emissor comprometido                       | Remover o emissor do `IssuerRegistry`; revogar credenciais emitidas por ele                                                                                           | Reemissão por emissor restaurado                           |
| C5 - PII em claro chega ao LLM (falha de DLP)   | Desativar o modo agente; corrigir *recognizer*; descartar *vault* e sessão                                                                                            | Reexecutar o experimento (US19) antes de reativar          |
| C6 - Conluio de guardiões                       | A recuperação agendada fica visível durante `RECOVERY_DELAY`; o dono não pode cancelá-la (por desenho, contra roubo de chave). Último recurso: `deactivate` (impede a tomada, encerra o DID) | Novo DID, nova credencial                                  |
| C7 - Injeção de prompt contorna o consentimento | Revogar consentimentos afetados; reforçar a checagem na ferramenta; incluir caso no teste                                                                             | Teste de regressão                                         |

**Comando de simulação (alvo):** `python -m ssi_poc4.incident.drill --cenario C1` executa a contenção, gera o registro do incidente e um rascunho de comunicação. O `tests/conformidade/test_simulacao_incidente.py` roda os cenários em `eth-tester`.

## 5. Comunicação (LGPD, art. 48; Resolução CD/ANPD nº 15/2024)

| Aspecto          | Regra aplicável                                                                                                                                          |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Quando comunicar | Incidente que possa acarretar risco ou dano relevante aos titulares                                                                                      |
| Prazo            | **3 dias úteis** a contar do conhecimento de que o incidente afetou dados pessoais, para ANPD e titulares (prazo em dobro para agentes de pequeno porte) |
| Complementação   | Até **20 dias úteis** da comunicação inicial, de forma fundamentada                                                                                      |
| Registro         | Todo incidente, **comunicado ou não**, deve ser registrado e mantido por no mínimo **5 anos**                                                            |
| Canal            | ANPD: formulário eletrônico de Comunicação de Incidente de Segurança (CIS). Titular: linguagem simples, por canal direto                                 |

**Modelo de comunicação ao titular (rascunho):**

> Assunto: Aviso de incidente de segurança envolvendo seus dados
> 1. **O que aconteceu e quando:** `<descrição curta e data de conhecimento>`.
> 2. **Quais dados foram afetados:** `<tipos de dados>`.
> 3. **Riscos para você:** `<consequências possíveis>`.
> 4. **O que já fizemos:** `<medidas de contenção e mitigação>`.
> 5. **O que você pode fazer:** `<ações recomendadas, ex.: revogar consentimentos, trocar a chave>`.
> 6. **Contato:** `<canal de privacidade>`.

## 6. Registro do Incidente

Cada incidente gera um registro JSON, **sem dados pessoais**, com ao menos: identificador, data de conhecimento, descrição, cenário, gravidade, tipos de dados e quantidade de titulares afetados, medidas de contenção e mitigação, causa, decisão de comunicar (com justificativa), forma e conteúdo da comunicação, responsáveis e datas. Conferir o rol mínimo do art. 10, § 1º, da Resolução. Retenção: 5 anos.

## 7. Pós-incidente e Revisão

1. **Análise de causa raiz** em até 5 dias úteis, registrada no incidente.
2. **Lições aprendidas** convertidas em teste de regressão e, se couber, em ajuste de RIPD (`ripd.md`) e do registro de operações.
3. **Revisão periódica** deste plano a cada épico concluído e após cada simulação ou incidente.

## 8. Limites

Não há SOC, monitoramento 24x7 nem Encarregado. O plano e o módulo comprovam **capacidade técnica de contenção** e **processo documentado**, mas a comunicação formal à ANPD só é exercitada por simulação.

## 9. Histórico

| Versão | Data                   | Alteração      |
| ------ | ---------------------- | -------------- |
| 0.1    | A preencher na emissão | Versão inicial |
| 0.2    | 2026-10-22             | Simulação automatizada de C1, C3 e C4 (`python -m ssi_poc4.incident.drill`, `tests/conformidade/test_simulacao_incidente.py`) |
