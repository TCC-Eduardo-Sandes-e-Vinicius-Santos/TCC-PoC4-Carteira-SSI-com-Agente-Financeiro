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

## Interface implementada (`DIDRegistry.sol`, Épico 1)

Construtor: `DIDRegistry(ownerDelay, recoveryDelay)`, em segundos. A implantação (`python -m ssi_poc4.chain.deploy`) lê `SSI_OWNER_DELAY` (padrão 48 h) e `SSI_RECOVERY_DELAY` (padrão 24 h).

| Função                                         | Quem         | Observações                                                                 |
| ---------------------------------------------- | ------------ | --------------------------------------------------------------------------- |
| `identityOwner(id)`                            | leitura      | Próprio endereço se nunca houve troca; `address(0)` se desativado           |
| `getIdentity(id)` / `getOperation(opId)`       | leitura      | Dono, versão, limiar, guardiões, operações pendentes / detalhes da operação |
| `recoveryVotes(id, novo)` / `vetoVotes(opId)`  | leitura      | Votos válidos na versão atual                                               |
| `scheduleChangeOwner(id, novo)`                | dono         | Uma pendente por vez; reverte com recuperação pendente                      |
| `scheduleSetGuardians(id, lista, limiar)`      | dono         | Até 10 guardiões; sem guardiões, limiar 0 (recuperação desligada)           |
| `cancel(opId)`                                 | dono         | Só operações do dono; recuperação reverte com `NotCancellable`              |
| `voteRecovery(id, novo)`                       | guardião     | Um voto por guardião por versão; no limiar, agenda a recuperação            |
| `veto(opId)`                                   | guardião     | No limiar, cancela; veto de recuperação incrementa `version` (zera votos)   |
| `execute(opId)`                                | qualquer um  | Após o atraso e na mesma `version` do agendamento                           |
| `deactivate(id)`                               | dono         | Imediato e irreversível; cancela pendências                                 |

Decisões de implementação que complementam as regras acima:

- **Voto repetido:** cada guardião vota uma única vez por `version`, mesmo que mude de candidato (`AlreadyVoted`).
- **Guardiões proibidos:** nem o dono atual nem o endereço original do DID podem ser guardiões, e um guardião não pode ser indicado como novo dono (`OwnerCannotBeGuardian`).
- **Erros customizados** (`NotOwner`, `NotGuardian`, `Deactivated`, `TooEarly`, `RecoveryPending`, `AlreadyVoted`, `StaleOperation`...): o cliente Python (`ssi_poc4.chain.client`) os traduz para `TransacaoRevertida.erro`.
- **Resolução:** `RegistroDID.resolver(did)` monta o documento DID só a partir da cadeia (método `EcdsaSecp256k1RecoveryMethod2020` com o dono atual; DID desativado fica sem método de verificação).

## `IssuerRegistry.sol` e `CredentialStatus.sol` (Épico 2)

| Função                                           | Quem                                  | Observações                                                                  |
| ------------------------------------------------ | ------------------------------------- | ---------------------------------------------------------------------------- |
| `IssuerRegistry.addIssuer(did)` / `removeIssuer` | administrador                         | Na PoC, quem implanta (regulador simulado); `transferAdmin` troca o admin    |
| `IssuerRegistry.isTrusted(did)`                  | leitura                               | O emissor é o **endereço do DID**, não a chave atual                         |
| `CredentialStatus.anchor(did, hash, validUntil)` | chave que controla o DID do emissor   | Exige emissor confiável; grava emissor, `signer`, datas; hash único          |
| `CredentialStatus.revoke(hash)`                  | chave que controla o DID do emissor   | Funciona mesmo se o emissor saiu do registro (precisa revogar o que emitiu)  |
| `CredentialStatus.statusOf(hash)`                | leitura                               | Emissor, `signer`, ancorada em, válida até, revogada, revogada em            |

Erros: `NotAdmin`, `AlreadyTrusted`, `NotTrusted` (registro); `NotTrustedIssuer`, `NotIssuerController`, `AlreadyAnchored`, `NotAnchored`, `AlreadyRevoked`, `InvalidValidity` (status).

O `CredentialStatus` recebe na implantação os endereços do `IssuerRegistry` e do `DIDRegistry` e os consulta por interfaces mínimas (`isTrusted`, `identityOwner`). Nenhum dos dois contratos recebe o DID do titular nem valores de atributos: o hash é calculado sobre os *digests* com sal (teste `tests/epico2/test_protecao.py`).

## `ConsentRegistry.sol` e `AuditLog.sol` (Épico 3)

| Função                                                          | Quem                          | Observações                                                                      |
| --------------------------------------------------------------- | ----------------------------- | -------------------------------------------------------------------------------- |
| `ConsentRegistry.register(holder, verifier, hash, validUntil, sig)` | qualquer conta (*relayer*) | `sig`: EIP-712 `Consent` da chave que hoje controla o DID do titular            |
| `ConsentRegistry.revoke(hash, sig)`                             | qualquer conta (*relayer*)    | `sig`: EIP-712 `Revocation` do titular; revogação é definitiva                   |
| `ConsentRegistry.isValid(hash, verifier)`                       | leitura                       | Registrado, não revogado, no prazo, verificador certo e DID do titular ativo     |
| `ConsentRegistry.statusOf(hash)`                                | leitura                       | Titular, verificador, validade, registrado em, revogado, revogado em              |
| `AuditLog.record(eventHash)`                                    | verificador                   | Uma vez por hash; guarda remetente e data                                        |
| `AuditLog.recordOf(eventHash)` / `count()`                      | leitura                       | Trilha pública, só hashes                                                         |

Domínio EIP-712: `name = "PoC4ConsentRegistry"`, `version = "1"`, `chainId` e o endereço do contrato. Assinaturas maleáveis (`s` na metade alta) são recusadas. Erros: `AlreadyRegistered`, `NotRegistered`, `AlreadyRevoked`, `InvalidSignature`, `InvalidValidity`, `AlreadyRecorded`, `EmptyHash`.

O DID do titular aparece como parâmetro do `ConsentRegistry` (pseudônimo, como no `DIDRegistry`), mas nunca como remetente; o recibo em si (atributos, finalidade) e os eventos de acesso ficam fora da cadeia, representados só por hashes.

## Correlação por remetente

Transações enviadas pelo próprio endereço do titular ligam o DID ao horário de cada ação. Para reduzir isso, `ConsentRegistry` e `AuditLog` aceitam registros enviados por um **relayer** (o verificador, que tem interesse no registro), com a autorização do titular assinada fora da cadeia (EIP-712). Só as operações do `DIDRegistry` partem do endereço do titular.
