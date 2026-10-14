# Contratos Solidity

Fontes `*.sol` desta pasta são compiladas por `python -m ssi_poc4.chain.compile` (no Docker, durante o build). O runtime recebe apenas ABI e bytecode em `build/contracts/`, sem o compilador. Enquanto não houver nenhum `.sol`, o build grava um manifesto vazio e segue normalmente.

Compilador: solc `0.8.24` (`SOLC_VERSION`), `evm_version = "paris"`, otimizador ligado.

| Contrato           | Épico | Guarda (nunca dado pessoal)                                     |
| ------------------ | ----- | --------------------------------------------------------------- |
| `DIDRegistry`      | 1     | Dono do DID, versão, guardiões, limiar, operações pendentes      |
| `IssuerRegistry`   | 2     | Endereços de emissores confiáveis                               |
| `CredentialStatus` | 2     | Hash da credencial e flag de revogação                          |
| `ConsentRegistry`  | 3     | Hash do recibo de consentimento, validade e revogação           |
| `AuditLog`         | 3     | Hash de eventos de acesso                                       |

## Especificação do `DIDRegistry`: recuperação social com *timelock*

O registro segue a ideia do ERC-1056 (o DID existe sem transação; o dono padrão é o próprio endereço), mas **não é** o `EthereumDIDRegistry` canônico: tem guardiões e operações com atraso. Por isso, o DID é resolvido pelo cliente da própria PoC (`ssi_poc4.chain`), e não por resolvers `did:ethr` de terceiros (ver `docs/arquitetura.md`, Interoperabilidade).

**Objetivo:** a recuperação precisa funcionar tanto na **perda** quanto no **roubo** da chave. Sem atraso, quem rouba a chave troca o dono ou os guardiões antes dos guardiões reagirem. Por isso, toda operação sensível do dono é agendada, e os guardiões podem vetá-la durante a janela.

| Operação                                   | Quem inicia          | Efeito                                         | Atraso                  | Quem pode cancelar                    |
| ------------------------------------------ | -------------------- | ---------------------------------------------- | ----------------------- | ------------------------------------- |
| `scheduleChangeOwner(novo)`                | dono                 | troca o dono                                   | `OWNER_DELAY` (ex.: 48h) | dono ou limiar de guardiões (veto)    |
| `scheduleSetGuardians(lista, limiar)`      | dono                 | troca guardiões e limiar; incrementa `version` | `OWNER_DELAY`           | dono ou limiar de guardiões (veto)    |
| `voteRecovery(novo)` até atingir o limiar  | guardiões            | agenda a troca de dono para `novo`             | `RECOVERY_DELAY` (ex.: 24h) | **somente** limiar de guardiões   |
| `execute(id)`                              | qualquer um          | aplica a operação depois do atraso             | -                       | -                                     |
| `deactivate()`                             | dono                 | encerra o DID (irreversível)                   | imediato                | -                                     |

Regras:

1. Votos são contados por guardião distinto e por `(version, novo)`; voto repetido reverte; qualquer mudança aplicada incrementa `version` e invalida votos e operações pendentes.
2. Quando a recuperação atinge o limiar, ela cancela as operações do dono que estiverem pendentes, e novos `scheduleChangeOwner`/`scheduleSetGuardians` revertem até ela ser executada ou vetada. Assim, quem roubou a chave não consegue "correr na frente" dos guardiões.
3. O dono não cancela a recuperação: se pudesse, quem roubou a chave também poderia.
4. O dono não pode ser guardião de si mesmo; limiar entre 1 e o número de guardiões.
5. Todos os agendamentos e execuções emitem eventos (base para o `AuditLog` e para a carteira alertar o titular).

**Risco residual assumido:** conluio da maioria dos guardiões (cenário C6). O titular vê a recuperação agendada durante `RECOVERY_DELAY` e, como último recurso, pode `deactivate()` o DID, o que impede a tomada mas encerra a identidade. O modelo pressupõe maioria honesta de guardiões, como toda recuperação social por limiar.

## Correlação por remetente

Transações enviadas pelo próprio endereço do titular ligam o DID ao horário de cada ação. Para reduzir isso, `ConsentRegistry` e `AuditLog` aceitam registros enviados por um **relayer** (o verificador, que tem interesse no registro), com a autorização do titular assinada fora da cadeia (EIP-712). Só as operações do `DIDRegistry` partem do endereço do titular.
