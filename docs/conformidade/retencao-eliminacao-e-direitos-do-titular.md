# Política de Retenção, Eliminação e Direitos do Titular

**Versão:** 0.2 | **Revisão:** 2026-10-22 | **Medidas PPSI:** 23.7, 25.4, 25.5 (apoia 23.6)

<div align="justify">&emsp;&emsp;
Esta política define quanto tempo cada dado é mantido, quando o tratamento termina, como a eliminação é feita e como os direitos do titular (LGPD, art. 18) são atendidos <strong>diretamente por software</strong>, já que a PoC não possui Encarregado. Os prazos são parâmetros de projeto (configuráveis em <code>config/retencao.yaml</code>), não exigências legais.
</div>

---

## 1. Retenção por Categoria

| Categoria                            | Prazo                                           | Gatilho do término (LGPD, art. 15)                 | Responsável pelo expurgo          |
| ------------------------------------ | ----------------------------------------------- | -------------------------------------------------- | --------------------------------- |
| Credencial e *disclosures*           | 12 meses de validade                            | Fim do período; revogação; eliminação pelo titular | Carteira                          |
| Recibo de consentimento (local)      | 12 meses após expirar                           | Fim do período; revogação                          | Carteira (`privacy/retention.py`) |
| Histórico de acessos (local)         | 12 meses                                        | Fim do período                                     | Carteira                          |
| Dados recebidos pelo verificador     | Fim da validade do consentimento (ex.: 30 dias) | Finalidade alcançada; revogação                    | Verificador simulado              |
| Sessão do agente e *vault* de tokens | Sessão                                          | Encerramento da sessão                             | Agente                            |
| Chaves, senha derivada, segredo TOTP | Enquanto a identidade existir                   | Eliminação pelo titular                            | Carteira                          |
| Hashes e DIDs na cadeia              | Permanente                                      | Não eliminável (ver seção 4)                       | n.a.                              |
| Comprovante de eliminação            | 5 anos (evidência)                              | n.a.                                               | Carteira                          |

## 2. Término do Tratamento e Eliminação (23.7)

**Situações de término (art. 15):** finalidade alcançada ou dado deixou de ser necessário; fim do período de tratamento; revogação do consentimento; determinação da autoridade.

**Conservação após o término (art. 16):** só nos casos legais (cumprimento de obrigação, estudo por órgão de pesquisa, transferência a terceiro, uso exclusivo do controlador anonimizado). Na PoC, a única conservação é a do **comprovante de eliminação**, que não contém dado pessoal.

### 2.1 Eliminação da identidade pelo titular (US20)

Passos executados por "Excluir identidade", nesta ordem:

1. Confirmar a intenção (senha + TOTP).
2. Revogar todos os consentimentos vigentes em `ConsentRegistry`.
3. Desativar o DID (`DIDRegistry.deactivate`).
4. Sobrescrever e remover o arquivo da carteira, as *disclosures*, o *vault* e o histórico local.
5. Gerar o **comprovante de eliminação**: hash do DID, data e lista de operações executadas, sem dado pessoal.
6. Notificar o verificador simulado para expurgar os dados ligados aos consentimentos revogados.

Limite técnico: a sobrescrita em disco não garante apagamento físico em SSDs e sistemas de arquivos com *journaling*. A política declara a limitação e recomenda disco cifrado.

### 2.2 Expurgo automático (US25)

`privacy/retention.py` varre periodicamente a carteira e o verificador simulado e remove o que passou do prazo da seção 1, registrando um evento de expurgo sem dado pessoal.

## 3. Direitos do Titular (25.4 e 25.5)

| Direito (art. 18)                                   | Função na carteira                 | Tratamento                                                                                                         |
| --------------------------------------------------- | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| I - Confirmação de tratamento / II - Acesso         | "Meus dados"                       | Lista atributos, recibos e histórico, com **forma e duração** de cada tratamento (do `registro-de-operacoes.yaml`) |
| III - Correção                                      | "Solicitar correção"               | Retificação por reemissão (seção 3.1)                                                                              |
| IV - Anonimização, bloqueio ou eliminação           | "Excluir identidade" / "Revogar"   | Seção 2.1                                                                                                          |
| V - Portabilidade                                   | "Exportar"                         | Arquivo cifrado da carteira e exportação em JSON (W3C VC), gratuitos                                               |
| VI - Eliminação de dados tratados com consentimento | "Revogar" + expurgo no verificador | Seção 2                                                                                                            |
| VII - Com quem houve uso compartilhado              | "Histórico de acessos"             | Verificador, finalidade, atributos e data                                                                          |
| VIII - Possibilidade de não consentir               | Tela de pedido de consentimento    | Informa as consequências de negar, antes de aprovar                                                                |
| IX - Revogação do consentimento                     | "Revogar"                          | Registro na cadeia; negação imediata pelo verificador e pelo agente                                                |

Todos os atendimentos são **gratuitos** e **imediatos**, dentro da carteira.

### 3.1 Retificação por reemissão (US21)

1. O titular escolhe o atributo e informa o valor correto na carteira.
2. A carteira envia o pedido ao banco simulado, que **valida** o valor (CPF com dígito verificador, enums válidos, datas coerentes) e confere com o cadastro (conferência manual simulada).
3. O banco corrige o cadastro, emite **nova credencial** (novos sais) e **revoga o hash da anterior** em `CredentialStatus`.
4. A carteira substitui a credencial e descarta a antiga. Consentimentos que citam a credencial anterior permanecem válidos apenas para os atributos não alterados; os demais exigem novo consentimento.
5. O verificador rejeita apresentações da credencial revogada.

**Validações automáticas:** formato e dígito verificador de CPF; domínio dos enums; coerência entre `data_nascimento` e `maior_de_18`. **Validação manual (simulada):** conferência do banco com documento do titular.

## 4. Limites Assumidos

- **Cadeia imutável:** DIDs e hashes permanecem. Como os hashes têm sal que só o titular detém (o emissor descarta os dele) e os sais são destruídos na eliminação, os registros restantes não permitem recuperar nem, na prática, correlacionar dados. Continuam sendo pseudônimos e não dados anonimizados.
- **Verificador simulado:** o expurgo depende de o verificador executar a rotina; em uso real exigiria contrato e auditoria (Controles 22 e 24, fora do escopo).
- **Backups do titular:** exportações já feitas por ele ficam sob sua responsabilidade.

## 5. Histórico

| Versão | Data                   | Alteração      |
| ------ | ---------------------- | -------------- |
| 0.1    | A preencher na emissão | Versão inicial |
| 0.2    | 2026-10-22             | Eliminação (US20), expurgo automático (US25) e "Meus dados" (US24) implementados e testados |
