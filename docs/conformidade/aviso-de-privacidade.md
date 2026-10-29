# Aviso de Privacidade

**Versão:** 1.1 | **Revisão:** 2026-10-27 | **Medidas PPSI:** 25.1, 25.6 (apoia 25.4)

> Este aviso é exibido na carteira antes do primeiro consentimento e pode ser reaberto a qualquer momento. A versão aceita é registrada no recibo de consentimento (campo `notice_version`). Todos os dados desta PoC são sintéticos e os papéis de banco e fintech são simulados.

---

## 1. Quem trata os seus dados

| Quem                   | Papel                                                       |
| ---------------------- | ----------------------------------------------------------- |
| **Você**               | Titular. Guarda seus dados na carteira, no seu dispositivo  |
| **Banco (simulado)**   | Controlador. Emite sua credencial a partir do cadastro dele |
| **Fintech (simulada)** | Controlador. Só recebe o que você autorizar                 |
| **Operadores**         | Não há. O assistente de IA e a blockchain rodam localmente  |

**Contato de privacidade:** `<definir: e-mail ou canal do repositório>`. Não há Encarregado formal nesta PoC.

## 2. Quais dados e para quê

| Dado                                                | Para quê                                                                                                 |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| Nome, CPF, data de nascimento                       | Identificar você no processo de conheça seu cliente (KYC)                                                |
| Maioridade (sim/não)                                | Provar que você tem 18 anos ou mais **sem mostrar sua data de nascimento**                               |
| Faixa de renda, restrição cadastral, faixa de score | Análise de crédito, **só se você autorizar**                                                             |
| Chave, senha e código TOTP                          | Proteger a sua carteira. Nunca saem do seu dispositivo                                                   |
| Texto que você escreve ao assistente                | Responder suas dúvidas. CPF, CNPJ, telefone, e-mail, chave Pix e seu nome (quando você se apresenta) são trocados por códigos antes de chegar ao modelo de IA |

Não tratamos dados pessoais sensíveis (como saúde, biometria ou religião).

## 3. Por que podemos tratar (base legal)

- **Seu consentimento** para compartilhar atributos com a fintech e para usar seus dados no assistente. Você pode retirá-lo quando quiser.
- **Obrigação legal e execução de contrato** pelo banco, na emissão da credencial (análise simulada).

## 4. Por quanto tempo

| O quê                                          | Por quanto tempo                                                                   |
| ---------------------------------------------- | ---------------------------------------------------------------------------------- |
| Credencial                                     | 12 meses de validade                                                               |
| Seu consentimento                              | O prazo que você escolher no pedido (ex.: 30 dias)                                 |
| Dados na fintech                               | Até o fim do consentimento, depois são apagados                                    |
| Recibos e histórico de acessos na sua carteira | 12 meses após expirar (você pode apagar antes)                                     |
| Conversa com o assistente                      | Não é guardada; termina com a sessão                                               |
| Registro na blockchain                         | Permanente, mas contém só códigos (hashes) e identificadores, **nunca seus dados** |

## 5. Com quem compartilhamos

Com a fintech, **somente** os atributos, para a finalidade e pelo prazo que você aprovou. Não compartilhamos com mais ninguém e **não enviamos dados para fora do país**: nenhuma chamada a serviços externos de IA.

## 6. A blockchain e a sua privacidade

A blockchain guarda apenas seu identificador (DID), códigos de verificação (hashes) e o estado de revogação. Como esses registros não podem ser apagados, eles **não contêm seus dados pessoais**. Ao eliminar sua identidade, as informações que permitiriam associar os códigos a você são destruídas.

## 7. O assistente de IA

O assistente roda no seu dispositivo (ou na sua rede), sem enviar texto a serviços externos de IA. Ele **não decide** sobre crédito: explica produtos e critérios públicos, e a decisão é da equipe da fintech, com revisão humana. Só consulta um atributo seu se houver autorização vigente para a fintech e para aquela finalidade, e recebe o mínimo: a faixa de renda, e não o valor; o sim/não da maioridade, e não a data de nascimento; um código no lugar do CPF e do nome. Cada consulta fica no histórico da sua carteira (qual atributo, para quê e se foi liberado), sem o valor.

As respostas se baseiam só em documentos públicos da fintech (produtos, política de crédito e perguntas frequentes). Nada do que você escreve é guardado nessa base nem usado para treinar a IA, e a conversa termina com a sessão. Em cada resposta você pode ver exatamente o que o modelo recebeu.

## 8. Seus direitos e como exercê-los

Tudo é feito gratuitamente, direto na carteira.

| Direito (LGPD, art. 18)                       | Onde exercer                                         |
| --------------------------------------------- | ---------------------------------------------------- |
| Confirmar que tratamos dados e acessá-los     | "Meus dados"                                         |
| Corrigir dados incorretos                     | "Solicitar correção" (o banco emite nova credencial) |
| Eliminar dados e sua identidade               | "Excluir identidade"                                 |
| Levar seus dados para outro serviço           | "Exportar" (JSON no modelo W3C)                 |
| Saber com quem compartilhamos                 | "Histórico de acessos"                               |
| Retirar um consentimento                      | "Revogar" em cada consentimento                      |
| Saber que pode não consentir e o que acontece | Em cada pedido, antes de aprovar                     |

Para revisar uma decisão automatizada ou fazer reclamação, use o contato acima. Você também pode recorrer à ANPD.

## 9. Segurança

Sua carteira é cifrada (AES-256-GCM) com uma chave derivada da sua senha, e a aplicação também pede um código temporário (TOTP) para abri-la. **Importante:** se alguém copiar o arquivo da carteira, o código temporário não ajuda; só a sua senha protege o arquivo. Por isso, use uma senha longa e exclusiva. Mantemos um plano de resposta a incidentes e, se houver risco ou dano relevante, você será avisado em linguagem clara. **Limitação da demonstração:** o ambiente roda localmente, sem TLS.

## 10. Menores de idade

A credencial só é emitida a quem tem 18 anos ou mais.

## 11. Mudanças neste aviso

Cada nova versão tem número próprio e a carteira pede um novo aceite antes de usá-la em consentimentos futuros.

| Versão | Data                   | Alteração      |
| ------ | ---------------------- | -------------- |
| 1.0    | 2026-10-22             | Versão inicial |
| 1.1    | 2026-10-27             | Assistente de IA (Épico 4): nome também é trocado por código, base de conhecimento pública, registro das consultas a atributos |
