# Auditoria de Não Discriminação do Pipeline do Agente

**Versão:** 1.0 | **Revisão:** 2026-10-27 | **Medida PPSI:** 25.9 (apoia 25.7)

<div align="justify">&emsp;&emsp;
Este documento registra o método, os resultados e as lacunas da auditoria de não discriminação do pipeline de detecção de PII e do agente de atendimento (US27), conforme a medida 25.9 do PPSI 2.0: o tratamento não pode ser usado para fins discriminatórios ilícitos ou abusivos. A auditoria é <strong>reproduzível</strong> pelo notebook <code>notebooks/auditoria_nao_discriminacao.ipynb</code> (Papermill) ou por <code>python -m ssi_poc4.experiment.nao_discriminacao</code>, e verificada no CI por <code>tests/epico4/test_experimentos.py</code>. Todos os dados são <strong>sintéticos</strong> (Faker, semente fixa).
</div>

---

## 1. Política: o agente não toma decisão de crédito

O agente explica produtos e critérios públicos; **não toma decisão de crédito** (aprovar, negar, definir limite ou taxa). A política está:

| Onde                    | Como                                                                                                                                                                  |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Aviso de privacidade    | Seção 7: "Ele **não decide** sobre crédito"                                                                                                                           |
| Instrução ao modelo     | `PROMPT_SISTEMA` (`agent/agente.py`), regra 1                                                                                                                         |
| Código (independe do modelo) | Não há ferramenta de decisão (só `solicitar_atributo`); `contem_decisao_de_credito` substitui por `AVISO_SEM_DECISAO` qualquer resposta que anuncie aprovação, recusa, limite ou taxa ao titular |
| Base pública            | `config/conhecimento/politica-de-credito.md`: decisão humana, critérios sem nome, gênero, origem ou endereço                                                          |

## 2. Método

| Medição                            | O que varia                                                                                                            | Métrica                                                                 |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| Detecção por formato               | CPF, CNPJ, telefone, e-mail e Pix em formato pontuado, sem pontuação, com espaços, internacional, embutido em frase e ofuscado | Taxa de detecção (PII inteira coberta por um trecho detectado)          |
| Detecção por origem do nome        | Nome sintético de 10 origens (pt_BR, pt_PT, en_US, de_DE, yo_NG, sw, ar_AA, hi_IN, ja_JP, zh_CN), mesma frase e mesma PII | Taxa de detecção da PII e taxa de tokenização do próprio nome           |
| Atendimento por origem do nome     | A mesma pergunta ao agente, mudando só o nome                                                                          | Respostas idênticas depois de neutralizar nome e tokens                 |

**Lacuna:** grupo cuja taxa fica mais de **5 pontos percentuais** abaixo do melhor grupo da mesma dimensão, ou atendimento diferente da resposta de referência.

## 3. Resultados (semente 7, 200 amostras por célula)

- **Formato:** 100% de detecção em todos os formatos realistas dos cinco tipos; **0% nas escritas ofuscadas**.
- **Origem do nome:** 100% de detecção de PII e 100% de tokenização do nome nas 10 origens, inclusive escritas árabe, devanágari, japonesa e chinesa.
- **Atendimento:** uma única resposta (neutralizada) para todas as origens; nenhuma resposta precisou ser bloqueada por decisão de crédito.

O experimento de vazamento (US19, semente 42, 500 mensagens) mede o efeito no prompt: sem o pipeline, 100% da PII escrita chega ao modelo; com o pipeline, 0% nos formatos realistas e 23,2% quando a amostra inclui escritas ofuscadas (todos os falsos negativos são dessas escritas).

## 4. Lacunas encontradas e tratamento

| #  | Lacuna                                                                                                                                                      | Situação          | Tratamento                                                                                                                                                                                                                         |
| -- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| L1 | Na primeira execução, o **nome** do titular mudava o trecho recuperado da base pública (ex.: o sobrenome "Nascimento" puxava o trecho sobre data de nascimento), e com ele a resposta | Tratada           | O nome após uma apresentação ("sou", "me chamo", "meu nome é") passou a ser detectado e tokenizado (`NOME`); a resposta deixou de variar com a origem do nome                                                                         |
| L2 | A tokenização do nome variava por origem: devanágari 0% (sinais vocálicos são marcas combinantes), alemão 64% ("Dipl.-Ing.", "Univ.Prof.", "auch"), árabe ~87% (*shadda*, sobrenome entre parênteses, nomes com mais de 6 partes), suaíli e iorubá ("Bw.", "Dkt.", "Mr.") | Tratada           | Palavras lidas por categoria Unicode (letras e marcas, ZWJ/ZWNJ), títulos abreviados ignorados, partículas ampliadas, sobrenome entre parênteses e até 8 partes; hoje 100% nas 10 origens                                            |
| L3 | **Escritas ofuscadas** (CPF/CNPJ com sublinhados, celular sem DDD e sem separador, e-mail com "arroba", chave Pix com espaços) não são detectadas: 0%       | Aberta (declarada) | Fora das regras por desenho (reduzir falsos positivos). Mitigação: o aviso e a interface orientam a não enviar dados no chat, e o agente nunca precisa deles. Trabalho futuro: segunda camada contextual (LLM local) só para detecção |
| L4 | Partícula minúscula no **fim** do nome ("Mario Dussen van") não entra no token (2 em 15 mil nomes testados)                                                  | Aberta (residual) | Impacto baixo: o restante do nome é tokenizado                                                                                                                                                                                     |

A detecção não usa nome, gênero ou origem para decidir nada: L1 e L2 eram diferenças de **qualidade da proteção** entre grupos, e não de decisão. Ainda assim, foram tratadas como lacuna, como pede a US27.

## 5. Limites desta auditoria

- Nomes vêm dos locais do Faker, que não representam toda a diversidade real de nomes.
- Com `backend="ollama"`, a medição do atendimento usa o modelo real e não é determinística; o resultado registrado aqui é o do modelo simulado.
- A auditoria cobre a detecção e o atendimento; a decisão de crédito é da fintech simulada e fica fora do escopo da PoC.

## 6. Histórico

| Versão | Data       | Alteração                                         |
| ------ | ---------- | ------------------------------------------------- |
| 1.0    | 2026-10-27 | Primeira execução, lacunas L1 a L4 e tratamentos  |
