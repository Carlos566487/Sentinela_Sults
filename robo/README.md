# Sentinela_Sults – Inativação de Usuários (SULTS)

O **Sentinela_Sults** é o robô de automação (RPA) que trata, de ponta a ponta, os chamados **"Solicitação: Solicitação de inativação de Usuário"** abertos no sistema **SULTS** da Óticas Diniz (`https://oticasdiniz.sults.com.br/`).

Ele funciona como um fluxo do Power Automate Desktop. Abre o **Microsoft Edge**, entra na SULTS, assume o chamado e copia o CPF do colaborador. Depois localiza a pessoa no cadastro de Colaboradores, clica em **Inativar Pessoa** e confere se a inativação foi concluída.

**Versão 3.0 — modo híbrido (API + navegador):** com o token da API v2 configurado, o robô **encontra** os chamados pela API do SULTS, **assume e inativa** pelo navegador (a API não tem essas ações) e, com a inativação garantida, **registra e fecha o chamado** pela API. Sem o token, tudo continua exatamente como antes (modo 100% navegador). Veja a [seção 2.3](#23-modo-api-v30).

---

## Sumário

1. [Visão geral do fluxo](#1-visão-geral-do-fluxo)
2. [Passo a passo completo (1º ao 32º)](#2-passo-a-passo-completo-1º-ao-32º) · [2.3 Modo API (v3.0)](#23-modo-api-v30) · [2.4 Abertura de chamados de criação (v3.3)](#24-abertura-de-chamados-de-criação-de-usuário-v33)
3. [Regras e travas de segurança](#3-regras-e-travas-de-segurança)
4. [Requisitos](#4-requisitos)
5. [Instalação](#5-instalação)
6. [Configuração (.env)](#6-configuração-env)
7. [Como executar](#7-como-executar)
8. [Primeira execução recomendada (MODO_TESTE)](#8-primeira-execução-recomendada-modo_teste)
9. [Execução automática (Agendador de Tarefas)](#9-execução-automática-agendador-de-tarefas)
10. [Logs, prints e códigos de saída](#10-logs-prints-e-códigos-de-saída)
11. [Estrutura do projeto](#11-estrutura-do-projeto)
12. [Manutenção: quando a SULTS mudar de layout](#12-manutenção-quando-a-sults-mudar-de-layout)
13. [Solução de problemas](#13-solução-de-problemas)
14. [Segurança e LGPD](#14-segurança-e-lgpd)
15. [Limitações conhecidas e próximos passos](#15-limitações-conhecidas-e-próximos-passos)
16. [Histórico de versões](#16-histórico-de-versões)

---

## 1. Visão geral do fluxo

```
Edge → SULTS → Chamados ─┬─ Fila > 0? ─ sim → Fila → 1º chamado é de inativação? ─ sim → "Assumir" → abre ───┐
                         │                                                    └ não → "Assumir" nele → volta ao 8º │
                         └─ não → Recebido > 0? ─ não → FIM                                                  │
                                                └─ sim → Recebido → 1º chamado de inativação → capta o CPF ←───┘
                                                   │
             nova guia → SULTS → Aplicativos → Unidades → Colaboradores
                       → + Nova Pessoa → CPF → Verificar CPF
                       → Editar pessoa já existente → Inativar Pessoa → Sim
                       → botão verde "Ativar Pessoa"? ─ sim → FIM (sucesso)
                                                       └ não → fecha e recomeça (até 3x)
```

**Tecnologia:** Python 3.10+ e [Playwright](https://playwright.dev/python/), controlando o **Microsoft Edge** já instalado no Windows. Não precisa baixar outro navegador.

---

## 2. Passo a passo completo (1º ao 32º)

A tabela abaixo é o **modo navegador**. No **modo API**, os passos 5º, 7º, 8º a 11º e 12º mudam e entram os passos 30º e 31º: veja a [seção 2.3](#23-modo-api-v30).

| Passo | Ação | Observação |
|---|---|---|
| 0º | Registrar no log o modo ativo (`api` ou `navegador`) e o motivo | Ex.: `0º - Modo ativo: navegador (USAR_API=false)` |
| 1º | Abrir o navegador **Edge** | Janela maximizada |
| 2º | Abrir `https://oticasdiniz.sults.com.br/` | |
| 3º | Digitar usuário | Vem do `.env` |
| 4º | Digitar senha | Vem do `.env` |
| 6º | Clicar em **Entrar** | Ordem 6 → 5 mantida conforme o ajuste validado em produção |
| 5º | Clicar em **Aplicativos** (canto esquerdo) | |
| 7º | Clicar no ícone **Chamados** | |
| 8º | Ler o contador da opção **Fila** (4ª opção) | Quando está zerada, a SULTS não mostra número, e o robô considera 0 |
| 8.1 | Fila ≠ 0 → clicar em **Fila** e ir para o **11º** | Os passos 9 e 10 são pulados |
| 8.2 | Fila = 0 → ir para o 9º | |
| 9º | Ler o contador da opção **Recebido** (1ª opção) | |
| 9.1 | Recebido ≠ 0 → ir para o 10º | |
| 9.2 | Recebido = 0 → **FIM** | Nada a processar |
| 10º | Clicar em **Recebido** | |
| 11º | Validar o enunciado do **1º chamado** da lista (Fila, se veio do 8.1; Recebido, se veio do 10º) | |
| 11.1 | É **"Solicitação:Solicitação de inativação de Usuário"** → 12º | |
| 11.2 | É outro assunto → clicar em **Assumir** nesse chamado e **voltar ao 8º** | Repete até achar um chamado de inativação ou a Fila zerar (limite `MAX_VOLTAS`, padrão 20). Em Recebido, o chamado já está assumido e não tem "Assumir". Nesse caso, para não ficar em ciclo, o robô procura o próximo chamado de inativação da lista e, se não houver, vai para **FIM** |
| 12º | Clicar em **Assumir** no chamado de inativação | Na Fila, clica no "Assumir" da linha e abre o chamado. Em Recebido, o chamado normalmente já está assumido e o passo só confere |
| 13º | Captar o **CPF do colaborador** em formato numérico | O robô lê o valor do campo na estrutura da página (veja a seção "Como o CPF é captado"). O print é só evidência |
| **14º** | **Armazenar o nº do chamado e o nº do CPF** (rastreabilidade) | Grava a linha do tratamento em `historico/rastreabilidade.csv` **antes** de qualquer alteração na SULTS. O resultado final é gravado no fim (veja a seção 2.2) |
| 15º | Abrir uma **nova guia** | A guia do chamado continua aberta |
| 16º | Abrir `https://oticasdiniz.sults.com.br/` | |
| 17º | Digitar usuário | Pulado se a sessão já estiver ativa (o normal, pois é o mesmo navegador) |
| 18º | Digitar senha | Idem |
| 19º | Clicar em **Entrar** | Idem |
| 20º | Clicar em **Aplicativos** | |
| 21º | Clicar no ícone **Unidades** | Se não achar, abre `…/empresa/i/grid/2` direto |
| 22º | Clicar em **Colaboradores** | |
| 23º | Clicar em **+ Nova Pessoa** | Se não achar, abre `…/pessoa/i/novo/2` direto |
| 24º | Inserir o CPF no campo da tela **Cadastro rápido de pessoa** | Digita o CPF no campo, com o mesmo efeito de colar com Ctrl+V |
| 25º | Clicar em **Verificar CPF** | |
| 26º | Clicar em **Editar pessoa já existente** | Antes, confere se o nome do aviso "CPF já cadastrado" é o mesmo do chamado |
| 27º | Clicar em **Inativar Pessoa** (botão vermelho em "Mais ações") | Se a pessoa **já estiver inativa**, pula para o 29º |
| 28º | Clicar em **Sim** em "Deseja realmente inativar esta pessoa?" | No `MODO_TESTE`, clica em **Não** |
| 29º | Verificar se **Mais ações** mostra o botão **verde "Ativar Pessoa"** | |
| 29.1 | Sim → 30º (modo API) ou 32º (modo navegador) | É a **garantia** de que a pessoa está inativa |
| 29.2 | Não → fechar o navegador e voltar ao **1º** | Até `MAX_TENTATIVAS` (padrão 3) |
| 30º | **(API)** Registrar a inativação no chamado: interação privada + status `RESOLVED` | Só no modo API, com 29.1 e `MODO_TESTE=false`. Depende de `FECHAR_CHAMADO` |
| 31º | **(API)** Concluir o chamado | Só com `FECHAR_CHAMADO=concluir` |
| 32º | **Finalizar e parar o processo** | Era o antigo 30º |

---

## 2.1 Como o CPF é captado (passo 13)

O CPF **não** é tirado de imagem nem de print. O robô lê o texto da página (o mesmo que o navegador mostra) e transforma em número:

1. Espera o campo **"CPF do colaborador"** aparecer no chamado. A SULTS carrega as interações alguns segundos depois da página.
2. Localiza o **rótulo** "CPF do colaborador" e lê **somente o valor logo abaixo dele**, sem pegar as datas e o "1/1 Visto" que aparecem depois. Também procura dentro de quadros (iframes) e dos **web components da SULTS (shadow DOM)**: desde a v3.2 a leitura entra nos `shadowRoot`, onde a SULTS desenha o chamado e a lista.
3. **Normaliza:** remove pontos, traços e espaços e fica só com os dígitos (`100.200.300-88` → `10020030088`).
4. Se vierem **10 dígitos** (o zero à esquerda se perdeu na digitação), completa com `0` (`6358431102` → `30040050009`).
5. **Valida os dígitos verificadores.** Se o CPF for inválido, o robô para sem inativar ninguém.

Variáveis disponíveis no código (`dados`):

| Campo | Exemplo | Uso |
|---|---|---|
| `dados["cpf"]` | `"10020030088"` | Digitação no passo 24, comparações, histórico |
| `dados["cpf_formatado"]` | `"100.200.300-88"` | Relatórios e leitura humana |
| `dados["nome"]` | `"Teste de Implantacao"` | Conferência do passo 26 |
| `dados["cnpj"]` | `"11222333000181"` | Histórico |

> **Por que o CPF é guardado como texto de 11 dígitos, e não como número inteiro?** Um número inteiro descarta o zero à esquerda (`30040050009` viraria `6358431102`), e o CPF deixaria de ser encontrado na SULTS. Se precisar do valor inteiro para algum cálculo, use `int(dados["cpf"])`. Para buscar ou exibir, use sempre o texto.

## 2.2 Rastreabilidade dos tratamentos (passo 14)

Logo depois de captar o CPF (13º) e **antes de qualquer alteração na SULTS**, o robô armazena o **nº do chamado** e o **nº do CPF** em **`historico/rastreabilidade.csv`**. O arquivo abre direto no Excel, separado por `;`. Cada tratamento é uma linha, e o resultado é atualizado no final:

| Coluna | Exemplo | Significado |
|---|---|---|
| `id_tratamento` | `20261009-101530-2694` | Identificador único (data-hora da execução + chamado) |
| `id_execucao` | `20261009-101530` | Execução do robô; aparece também no log do dia |
| `chamado` | `2694` | Nº do chamado na SULTS |
| `cpf` | `10020030088` | CPF numérico, 11 dígitos |
| `cpf_formatado` | `100.200.300-88` | CPF para leitura |
| `colaborador` | `Teste de Implantacao` | Nome informado no chamado |
| `cnpj_loja` | `11222333000181` | CNPJ da loja solicitante |
| `inicio` / `fim` | `09/10/2026 10:15:38` | Quando o tratamento começou e terminou |
| `tentativas` | `1` | Quantas vezes o passo 29.2 levou a uma nova tentativa |
| `resultado` | `inativado` | `em_andamento`, `inativado`, `inativado_sem_fechar_chamado`, `modo_teste`, `nao_confirmado`, `parada` ou `erro` |
| `detalhe` | `Nome divergente: ...` | Motivo de parada ou erro |
| `modo` | `api` | **(v3.0)** `api` ou `navegador` |
| `origem_cpf` | `api` | **(v3.0)** De onde veio o CPF: `api` (timeline) ou `tela` |
| `interacao_id` | `9812` | **(v3.0)** Id da interação registrada no chamado (passo 30º) |
| `chamado_fechado` | `resolvido` | **(v3.0)** `resolvido`, `concluido` ou `nao` |

Exemplo:

```
id_tratamento;id_execucao;chamado;cpf;cpf_formatado;colaborador;cnpj_loja;inicio;fim;tentativas;resultado;detalhe;modo;origem_cpf;interacao_id;chamado_fechado
20261009-101530-2694;20261009-101530;2694;10020030088;100.200.300-88;Teste de Implantacao;11222333000181;09/10/2026 10:15:38;09/10/2026 10:16:02;1;inativado;;api;api;9812;resolvido
```

> Um `rastreabilidade.csv` antigo (sem as 4 colunas novas) continua sendo lido: as linhas antigas são mantidas, com as colunas novas vazias, e o cabeçalho é atualizado na próxima gravação.

**Chamados encerrados com êxito (`historico/chamados_encerrados.csv`):** cada chamado fechado pelo robô ou pelo painel ganha uma linha, para o histórico e a rastreabilidade dos chamados fechados. Colunas: `data_encerramento`, `chamado`, `situacao` (`resolvido`/`concluido`), `cpf`, `cpf_formatado`, `colaborador`, `cnpj_loja`, `interacao_id`, `id_tratamento` (liga à rastreabilidade), `origem` (`robo`/`painel`) e `mensagem`. Só entra quem foi encerrado de fato (com `MODO_TESTE` ou `FECHAR_CHAMADO=nao`, nada é registrado). O painel mostra esse arquivo na tela **Chamados encerrados**.

Regras:

- O registro é feito **antes** da inativação. Se o robô travar no meio, a linha fica com `em_andamento` e mostra exatamente qual chamado e qual CPF estavam sendo tratados.
- Se o mesmo chamado aparecer de novo (ele continua aberto na SULTS), o log avisa: `14º - Chamado #2694 já foi tratado antes: inativado em ...`, e uma nova linha é criada.
- Paradas antes do passo 14 (ex.: CPF inválido) também são registradas, com o motivo em `detalhe`.
- Se o arquivo estiver **aberto no Excel** no momento da gravação, o registro vai para `historico/rastreabilidade_pendente_<execução>.csv`, sem perder dados. Feche o Excel antes de rodar o robô.
- Para localizar um tratamento: filtre a coluna `chamado` ou `cpf` no Excel, ou procure o `id_execucao` no log do dia.

## 2.3 Modo API (v3.0)

**Quando liga:** `USAR_API=true` **e** `SULTS_API_TOKEN`, `SULTS_API_USUARIO_ID` e `SULTS_CATEGORIA_INATIVACAO_ID` preenchidos no `.env`. Se faltar qualquer um deles, o robô funciona **exatamente como antes** (modo navegador) e o log diz o motivo no passo 0º.

**Por que híbrido:** a API v2 do SULTS consegue **listar** chamados, **ler** as interações, **registrar** interações e **concluir** chamados. Ela **não** tem endpoint para **assumir** chamado nem para **inativar pessoa**. Por isso essas duas ações continuam no navegador. Detalhes da API em [`docs/API_SULTS.md`](docs/API_SULTS.md).

```
API: lista os chamados do assunto de inativação ─ vazio → FIM (sem abrir o navegador)
  │  escolhe 1: primeiro os já assumidos pelo robô, depois os da Fila (mais antigo primeiro)
Edge → login → abre /chamados/interacoes/{id} → "Assumir" → API confirma o responsável
  → CPF pela API (timeline) ou pela tela → rastreabilidade → passos 15º a 29º (iguais)
  → 29.1 garantido? → API: interação privada + RESOLVED (30º) → concluir (31º, opcional) → FIM (32º)
```

| Passo | Modo navegador | Modo API |
|---|---|---|
| 8º a 11º | Contadores Fila/Recebido, enunciado do 1º chamado, 11.2 (assume outros assuntos) | **API** lista por assunto (`categoryId`) e situação `NEW, IN_PROGRESS, AWAITING_ASSIGNEE`. Chamados de **outro responsável** são ignorados e registrados no log. **O 11.2 não existe**: nenhum chamado de outro assunto é assumido |
| 5º e 7º | Aplicativos → Chamados | Não usados: o chamado é aberto direto pelo endereço |
| 12º | "Assumir" na lista | Abre o chamado e clica em **Assumir**. Se o botão não estiver na tela do chamado, clica no "Assumir" da linha `#{id}` na Fila. Depois **confere pela API** que o responsável virou o robô; se não virou: **parada de segurança** |
| 13º | CPF pela tela | CPF pela **timeline da API** (rótulo "CPF do colaborador" no `messageHtml`). Se não achar (ou faltar o nome para a conferência), lê pela tela. O log e a rastreabilidade registram a origem (`api`/`tela`) |
| 15º a 29º | — | **Iguais** (sem nenhuma alteração) |
| 30º | — | Mensagem de encerramento (`MENSAGEM_ENCERRAMENTO`, padrão: *"Informamos que a remoção do usuário foi realizada com sucesso no sistema SULTS."*), **visível ao solicitante** (`ENCERRAMENTO_PRIVADO=false`), com status `RESOLVED`. O chamado encerrado com êxito é registrado em `historico/chamados_encerrados.csv` |
| 31º | — | `ticket/conclude`, só com `FECHAR_CHAMADO=concluir` |

**Garantia antes de mexer no chamado:** os passos 30º e 31º só acontecem quando o 29.1 confirmou o botão verde **"Ativar Pessoa"** (inclusive quando a pessoa já estava inativa) **e** `MODO_TESTE=false`. Em `MODO_TESTE`, o log mostra `MODO_TESTE: interação não enviada`.

**`FECHAR_CHAMADO`:**

| Valor | O que faz depois da garantia do 29.1 |
|---|---|
| `resolver` (padrão) | Interação privada + situação **Resolvido** |
| `concluir` | Igual ao `resolver` e, em seguida, **conclui** o chamado |
| `nao` | Não escreve nada no chamado (use só na fase de testes). O log avisa que a pessoa foi inativada e o chamado ficou aberto |

**Se a API falhar no 30º ou no 31º:** a inativação **não é desfeita**. A rastreabilidade recebe `inativado_sem_fechar_chamado`, com o erro em `detalhe`, e o robô termina com **código de saída 5**. Feche o chamado manualmente.

**Regras da API respeitadas pelo `sults_api.py`:** cabeçalho `Authorization: <token>` **sem** `Bearer`; no mínimo 0,5 s entre requisições (limite de 2/s); no 429 ou 5XX espera 1, 2, 4 e 8 s e tenta de novo; **nunca** repete no 400, 401 ou 404; timeout de 30 s; o token **nunca** aparece em log, print ou mensagem de erro.

---

## 2.4 Abertura de chamados de criação de usuário (v3.3)

O `abertura_chamados.py` abre na SULTS um chamado **"Solicitação de Criação de Usuário"** para cada pedido de
primeiro acesso da planilha de controle (Forms → `Controle_Acesso_SULTS.xlsx`). O painel usa o mesmo módulo, na
página **Cadastro de colaboradores › 1 · Abrir os chamados dos colaboradores**.

**Endpoint:** `POST /api/v2/chamados/ticket/add`. A resposta traz o código do chamado criado (`{"id": 4127}`).

| Campo da API | Valor usado | Origem |
|---|---|---|
| `requesterUserId` | Usuário do robô, ou o solicitante da loja em `COMPANY_TO_ADMIN` | `CRIACAO_SOLICITANTE_ID` / `unidades_sults.csv` |
| `subject` | `Solicitação de Criação de Usuário · Forms <nº do pedido>` | Fixo + nº do pedido (evita duplicar) |
| `direction` | `ADMIN_TO_ADMIN` (padrão) ou `COMPANY_TO_ADMIN` | `CRIACAO_DIRECAO` |
| `messageHtml` | Formulário no mesmo modelo das lojas (ver abaixo) | Planilha |
| `inboundDepartmentId` | `16` (Tecnologia) | `CRIACAO_DEPARTAMENTO_ID` |
| `categoryId` | `9` (Solicitação de Criação de Usuário) | `CRIACAO_CATEGORIA_ID` |
| `assigneeUserId` | Vazio = Fila | `CRIACAO_RESPONSAVEL_ID` |
| `companyId` | Só em `COMPANY_TO_ADMIN` | `unidades_sults.csv` |
| `dueDate` | Abertura + N horas, em UTC | `CRIACAO_PRAZO_HORAS` |

**Mensagem:** os mesmos rótulos do formulário das lojas (Nome completo do colaborador, CPF do colaborador,
Telefone de contato, Cargo / Função, Nome do Diretor Responsável, CNPJ da loja) e a tabela com
"Qual tipo de visualização o colaborador (a) vai ter acesso?". Todo texto é escapado (`html.escape`).

**Como rodar:**

```powershell
..\.venv\Scripts\python abertura_chamados.py abrir pedidos.csv          # respeita MODO_TESTE do .env
..\.venv\Scripts\python abertura_chamados.py aprender-unidades 200      # só para COMPANY_TO_ADMIN
```

CSV de entrada (`;`, UTF-8): `id_pedido;nome;cpf;telefone;cargo;cnpj;diretor;visao`.

**Garantias:**

- **MODO_TESTE=true:** nada é criado. O resultado traz o corpo que seria enviado, com o CPF mascarado.
- **Sem chamado duplicado:** antes de criar, confere o registro local (`historico/chamados_abertos.csv`) e os
  chamados do assunto abertos na SULTS nos últimos 30 dias, pelo título com o nº do pedido.
- **Sem repetição cega:** na criação, falha de rede ou erro 5XX **não** é repetida automaticamente (o chamado pode
  ter sido criado). O pedido fica `incerto` e é conferido na SULTS antes de qualquer nova tentativa. O 429 é
  repetido, porque nele a SULTS recusou sem gravar.
- **Validação antes de enviar:** nome completo, CPF (dígitos verificadores) e CNPJ com 14 dígitos.

**Registro (`historico/chamados_abertos.csv`):** `data`, `id_pedido`, `chamado`, `situacao` (`aberto`, `incerto`,
`erro`), `cpf`, `cpf_formatado`, `colaborador`, `cnpj_loja`, `titulo`, `direcao`, `id_execucao`, `detalhe`.

**Resultados possíveis:** `aberto`, `ja_aberto`, `teste`, `invalido`, `incerto` e `erro`. Códigos de saída:
`0` tudo certo, `1` algum pedido com erro ou incerto, `2` API desligada ou token recusado.

---

## 2.5 Cadastro real de colaboradores (v3.4)

O `cadastro_colaboradores.py` cadastra pessoas na SULTS pela API v2 (módulo Empresas), a partir das planilhas
(pedidos do Forms ou planilha anexada ao chamado), exportadas pelo painel em CSV.

```powershell
..\.venv\Scripts\python cadastro_colaboradores.py cadastrar colaboradores.csv   # respeita MODO_TESTE
..\.venv\Scripts\python cadastro_colaboradores.py sincronizar                    # unidades e cargos da SULTS
```

CSV (`;`): `id_pedido;nome;cpf;celular;email;cnpj;unidade_id;cargo;job_title_id;tipo;login`.

| Campo da API (`POST /api/v2/empresa/user/add`) | Origem |
|---|---|
| `name`, `cpf`, `phones` (≥ 1 celular) | Planilha |
| `emails` | Só o corporativo (gerado pelo painel) |
| `affiliation.companyId` | `unidade_id` da linha (Unidade ID da Base SULTS) ou `unidades_sults.csv` |
| `affiliation.jobTitleId` | `job_title_id` da linha ou nome do cargo em `cargos_sults.csv` |
| `affiliation.type` | `tipo` (Funcionário/Proprietário/Terceirizado) ou `CADASTRO_TIPO_PADRAO` |

Garantias: MODO_TESTE não cria nada; sem duplicar pelo CPF (`historico/colaboradores_criados.csv`); falha de
rede/5XX na criação não é repetida (fica `incerto` e é conferida na SULTS antes de nova tentativa); 403/5XX do
módulo viram "módulo indisponível" (código de saída 3). Resultados: `criado`, `ja_criado`, `teste`, `invalido`,
`incerto`, `erro`.

---

## 2.6 Chamados do cadastro: encerramento e chamado do diretor (v3.5)

Além de `abrir`, o `abertura_chamados.py` tem:

```powershell
..\.venv\Scripts\python abertura_chamados.py encerrar concluidos.csv     # id_pedido;chamado;nome;cpf;login;email;senha;operador
..\.venv\Scripts\python abertura_chamados.py concluir-origem resumo.csv  # chamado_origem;linha;nome;resultado;login;chamado
```

- **Planilha 2:** `id_pedido` no formato `CH4567-L3` (chamado do diretor + linha); título `· Chamado 4567 L3`.
- **encerrar:** interação com login e e-mail + `RESOLVED` + conclusão do chamado do colaborador. Na Planilha 2 publica
  no chamado do diretor (interação pública) nome, login, senha provisória e o nº do chamado. Registros:
  `historico/chamados_abertos.csv` (situação `concluido`) e `historico/chamados_origem.csv` (`informado`).
- **concluir-origem:** resumo (sem senha e sem CPF) + `RESOLVED` + conclusão do chamado do diretor (`concluido`).
- A **senha** só existe no CSV temporário do painel (apagado em seguida) e na interação ao diretor: nunca vai para
  registro, log ou saída `@@RESULTADO`. Em `MODO_TESTE` nada é enviado e a prévia mostra a senha mascarada.
- Repetir não duplica: chamado já concluído, diretor já informado e chamado do diretor já concluído são pulados.

---

## 2.7 E-mail corporativo no cPanel (v3.6)

`cpanel_api.py` (UAPI, `https://cpanel.oticasdiniz.com.br:2083/execute/...`, cabeçalho `Authorization: cpanel
<usuário>:<token>`) e o `encerrar` do `abertura_chamados.py`:

1. Lê as caixas do domínio (`Email/list_pops`) e grava os logins em `caixas_email_logins.csv` (para o painel).
2. Para cada colaborador: se o login já tem caixa que **não** foi criada pelo robô para este pedido → `invalido`
   ("escolha outro login"); senão cria a caixa (`Email/add_pop`, **POST**, cota ilimitada, sem e-mail de boas-vindas)
   com a **mesma senha provisória da SULTS** e registra em `historico/caixas_email.csv` (sem senha).
3. Só depois conclui o chamado do colaborador (e informa o diretor, na Planilha 2). Falha na caixa = chamado não é
   concluído.

- Falha de rede/5XX na criação não é repetida: o robô confere se a caixa existe antes de seguir (`CpanelResultadoIncerto`).
- A senha vai só no corpo do POST e na interação ao diretor; é retirada até das mensagens de erro.
- `MODO_TESTE`: só lê e informa "caixa seria criada".
- `python abertura_chamados.py listar-caixas` atualiza a lista de logins usados.
- Variáveis: `CPANEL_FRANQUIAS_URL`, `CPANEL_FRANQUIAS_USUARIO`, `CPANEL_FRANQUIAS_TOKEN`, `CPANEL_FRANQUIAS_DOMINIO`.
  Sem as três primeiras, o encerramento segue sem e-mail. Token inválido = código de saída 2.
- Testes: `tests/test_cpanel.py`.

---

## 3. Regras e travas de segurança

O robô **para sem inativar ninguém** ("parada de segurança", código de saída 3) quando:

| Situação | Motivo |
|---|---|
| O chamado não tem CPF, tem mais de um CPF diferente ou o CPF é inválido (dígitos verificadores) | Evita inativar a pessoa errada |
| O CPF **não está cadastrado** na SULTS | A tela de "Nova pessoa" é só consultada. O robô nunca salva cadastro novo |
| O **nome do chamado** é diferente do nome que a SULTS mostra para aquele CPF | Pode ser erro de digitação no chamado. Pode ser desligada com `CONFERIR_NOME=false` |
| **(Modo API)** Depois de "Assumir", a API não mostra o robô como responsável | Evita inativar com base num chamado que não ficou com o robô |
| **(Modo API)** O botão "Assumir" do chamado não foi encontrado (nem na tela do chamado, nem na Fila) | O HTML da Fila é salvo em `logs/diagnostico_fila_assumir_*.html` |

Outras regras:

- **"Ativar Pessoa" × "Inativar Pessoa":** o robô exige o texto exato do botão, para nunca confundir um com o outro.
- **Repetição limitada:** o passo 29.2 ("volte ao 1º") é repetido no máximo `MAX_TENTATIVAS` vezes. Isso evita um ciclo infinito se a SULTS estiver instável.
- **Chamados da Fila com outros assuntos são assumidos** (passo 11.2), como definido no processo. Eles passam a ficar com o usuário do robô em "Recebido" e precisam ser tratados por uma pessoa. Isso acontece também no `MODO_TESTE`. **No modo API isso não acontece:** a busca já traz só o assunto de inativação.
- **Volta ao passo 8 limitada** a `MAX_VOLTAS` (padrão 20), para não ficar em ciclo infinito.
- **Pessoa já inativa:** se o botão verde "Ativar Pessoa" já estiver na tela, o robô não clica em nada e finaliza com sucesso.

---

## 4. Requisitos

- Windows 10/11 com **Microsoft Edge** instalado
- **Python 3.10 ou superior** (python.org). Na instalação, marque **"Add Python to PATH"**
- Usuário da SULTS com permissão para **Chamados** e para **Unidades → Colaboradores** (inativar pessoa)
- Bibliotecas (instaladas automaticamente): `playwright`, `python-dotenv`, `requests`
- **(Modo API)** Um **token v2** da API do SULTS (seção 6.1)

---

## 5. Instalação

O robô fica em `C:\Agentes\Sentinela_Sults\robo`, dentro da pasta única do projeto (junto com o painel).

1. Clone o repositório em `C:\Agentes` (ou copie a pasta `Sentinela_Sults`).
2. Na raiz, dê dois cliques em **`instalar.bat`**: ele cria o ambiente Python único (`..\.venv`), instala as
   dependências do robô e do painel e cria o `robo\.env` a partir do modelo.
3. Preencha o **`robo\.env`** (veja a seção 6).

Instalação manual (opcional, pelo terminal na raiz `Sentinela_Sults`):

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

**PyCharm:** se aparecer "No Python interpreter configured", clique em **"Create a virtual environment using requirements.txt"**.

---

## 6. Configuração (.env)

| Variável | Padrão | Para que serve |
|---|---|---|
| `SULTS_URL` | `https://oticasdiniz.sults.com.br/` | Endereço da SULTS |
| `SULTS_USUARIO` | — | Usuário de login (**obrigatório**) |
| `SULTS_SENHA` | — | Senha (**obrigatório**) |
| `NAVEGADOR_CANAL` | `msedge` | Navegador usado (`msedge` = Edge) |
| `HEADLESS` | `false` | `true` roda sem mostrar a janela |
| `MANTER_NAVEGADOR_ABERTO` | `true` | Deixa o Edge aberto no final, para conferência |
| `TIMEOUT_MS` | `30000` | Tempo máximo de espera por um botão ou tela (ms) |
| `LENTIDAO_MS` | `250` | Pausa entre ações (ms), no estilo RPA |
| `MAX_TENTATIVAS` | `3` | Limite de repetições do passo 29.2 |
| `MAX_VOLTAS` | `20` | Limite de voltas 11.2 → 8º (chamados de outros assuntos assumidos em uma execução) |
| `MODO_TESTE` | `false` | `true` faz todo o fluxo, mas clica em **Não** no passo 28 |
| `CONFERIR_NOME` | `true` | Confere se o nome do chamado é o mesmo da SULTS antes de inativar |
| `EMAIL_INATIVACAO` | `nao` | Depois da garantia do 29.1: `suspender` = inativa a caixa `@franquias` do colaborador no cPanel (acesso, recebimento e envio; reversível); `excluir` = apaga a caixa **com as mensagens** (irreversível). O e-mail vem da página da pessoa na SULTS |
| `PLANILHA_INATIVACOES` | `historico/Inativacoes_SULTS.xlsx` | Planilha definitiva: uma linha por pessoa inativada em Produção (chamado, datas, colaborador, solicitante) |
| `INCLUIR_AGUARDANDO_SOLICITANTE` | `false` | Também busca (só com a API) chamados com status *Aguardando solicitante*. Se o solicitante respondeu com um CPF válido, vale o da resposta pública mais recente |
| `SULTS_URL_CHAMADOS` | `…/chamados/fila` | Endereço de apoio, usado só se o ícone Chamados não aparecer |
| `SULTS_URL_UNIDADES` | `…/empresa/i/grid/2` | Endereço de apoio, usado só se o ícone Unidades não for encontrado |
| `SULTS_URL_NOVA_PESSOA` | `…/pessoa/i/novo/2` | Endereço de apoio, usado só se o botão "+ Nova Pessoa" não for encontrado |
| `USAR_API` | `false` (se a variável não existir) | **(v3.0)** `true` liga o modo API, se as três variáveis abaixo estiverem preenchidas |
| `SULTS_API_URL` | `https://api.sults.com.br` | **(v3.0)** Endereço da API |
| `SULTS_API_TOKEN` | — | **(v3.0)** Token **v2** (seção 6.1). **Segredo:** só no `.env` |
| `SULTS_API_USUARIO_ID` | — | **(v3.0)** Id do usuário do robô na SULTS (autor das interações) |
| `SULTS_CATEGORIA_INATIVACAO_ID` | — | **(v3.0)** Id do assunto "Solicitação de inativação de Usuário" |
| `FECHAR_CHAMADO` | `resolver` | **(v3.0)** `resolver`, `concluir` ou `nao` (seção 2.3). Valor inválido = `nao` |
| `MENSAGEM_ENCERRAMENTO` | `Informamos que a remoção do usuário foi realizada com sucesso no sistema SULTS.` | **(v3.0)** Texto enviado no chamado ao encerrá-lo (passo 30º) |
| `ENCERRAMENTO_PRIVADO` | `false` | **(v3.0)** `false` = o solicitante vê a mensagem; `true` = interação interna |

> O `.env` contém senha e token. Ele está no `.gitignore` e **não deve** ser enviado ao Git nem copiado para o `.env.example`.

### 6.1 Como gerar o token v2

1. Entre na SULTS com um usuário **administrador**.
2. Vá em **Segurança > API > Gestão de Tokens v2** e gere um token novo. Um token **v1 não funciona** na v2 (a API responde 401).
3. Copie o token e cole em `SULTS_API_TOKEN=` no `.env`, **sem** a palavra `Bearer`.

### 6.2 Como descobrir os ids (`ferramentas/descobrir_ids.py`)

Escolha um chamado de inativação que esteja **assumido pelo usuário do robô** (ex.: #2694) e rode, na pasta do projeto:

```bat
..\.venv\Scripts\python ferramentas\descobrir_ids.py 2694
```

A ferramenta só **lê** a API e mostra:

- `category.id` / `category.name` → copie o id para `SULTS_CATEGORIA_INATIVACAO_ID`;
- `assigneeUser.id` / `assigneeUser.name` → se o nome for o do usuário do robô, copie o id para `SULTS_API_USUARIO_ID`;
- os eventos da timeline (tipo e os primeiros 300 caracteres de cada mensagem) e se o "CPF do colaborador" aparece na API. Se não aparecer, o passo 13 lê o CPF pela tela, sem problema.

---

## 7. Como executar

- **Pelo Windows:** dois cliques em `executar_robo.bat` (raiz) ou `robo\executar_agente.bat`.
- **Pelo PyCharm:** botão direito em `agente_inativacao_sults.py` → **Run**.
- **Pelo terminal (na pasta robo):** `..\.venv\Scripts\python agente_inativacao_sults.py`

Cada execução processa **um** chamado de inativação. Se houver vários, rode de novo ou agende (seção 9).

---

## 8. Primeira execução recomendada (MODO_TESTE)

Antes de usar em produção, valide o fluxo completo **sem inativar ninguém**:

1. No `.env`, coloque `MODO_TESTE=true`.
2. Execute. O robô faz todos os passos até a janela "Deseja realmente inativar esta pessoa?" e clica em **Não**.
3. Confira o log e o print `*_modo_teste.png`.
4. Volte para `MODO_TESTE=false`.

**Primeiro teste do modo API (v3.0):**

1. Preencha `SULTS_API_TOKEN` no `.env` (seção 6.1).
2. Rode `..\.venv\Scripts\python ferramentas\descobrir_ids.py 2694`.
3. Preencha `SULTS_API_USUARIO_ID` e `SULTS_CATEGORIA_INATIVACAO_ID` no `.env`, com `USAR_API=true`.
4. Rode com `MODO_TESTE=true` e `FECHAR_CHAMADO=nao`. Confira no log o `0º - Modo ativo: API + navegador`, a lista da API (8º/9º), o "Assumir" confirmado pela API (12º) e a origem do CPF (13º).
5. Depois, com `MODO_TESTE=false` e `FECHAR_CHAMADO=resolver`, num chamado real: confira no SULTS a interação privada e a situação **Resolvido**.

---

## 9. Execução automática (Agendador de Tarefas)

1. Abra o **Agendador de Tarefas** do Windows → **Criar Tarefa Básica**.
2. Gatilho: **Diariamente**, repetindo a cada 30 minutos (ou o intervalo desejado).
3. Ação: **Iniciar um programa** → `C:\Agentes\Sentinela_Sults\executar_robo.bat`. Em "Iniciar em", coloque `C:\Agentes\Sentinela_Sults`.
4. No `.env`, use `HEADLESS=true` e `MANTER_NAVEGADOR_ABERTO=false`, para que cada execução termine sozinha.

---

## 10. Logs, prints e códigos de saída

- **Rastreabilidade:** `historico/rastreabilidade.csv`, com o nº do chamado e o CPF completo (veja a seção 2.2).
- **Diagnóstico:** se a lista da Fila ou de Recebido não for reconhecida, o HTML da tela é salvo em `logs/diagnostico_*.html`. Envie esse arquivo para o suporte do projeto ajustar os seletores.
- **Logs:** `logs/execucao_AAAAMMDD.log`. Registra cada passo com data e hora. O CPF aparece mascarado (ex.: `300.***.***-09`).
- **Prints:** pasta `prints/`, com capturas nos momentos importantes:

| Arquivo | Quando |
|---|---|
| `*_chamado_aberto.png` | Chamado aberto (11º) |
| `*_pessoa_inativada.png` | Sucesso (29.1) |
| `*_inativacao_nao_confirmada.png` | 29.2 |
| `*_modo_teste.png` | Execução em MODO_TESTE |
| `*_nome_divergente.png`, `*_cpf_nao_cadastrado.png`, `*_parada.png` | Paradas de segurança |
| `*_erro.png` | Qualquer erro inesperado |

**Códigos de saída** (úteis no Agendador):

| Código | Significado |
|---|---|
| 0 | Sucesso, nada a processar ou MODO_TESTE |
| 1 | Erro inesperado (ver log/print). No modo API, também: API indisponível ao buscar os chamados |
| 2 | Usuário/senha não preenchidos no `.env`. No modo API, também: token recusado pela API (401) |
| 3 | Parada de segurança (verificar o chamado manualmente) |
| 4 | Inativação não confirmada após `MAX_TENTATIVAS` |
| **5** | **(v3.0)** Pessoa **inativada**, mas a API falhou ao registrar/fechar o chamado (`inativado_sem_fechar_chamado`). Feche o chamado manualmente |

Exemplo de log de sucesso:

```
1º - Abrindo navegador (msedge) - tentativa 1 de 3
...
8º - 'Fila' = 1
8.1 - Fila diferente de 0 -> clicando em 'Fila'
12º - Clicando em 'Assumir' no chamado: #2691 ... Solicitação de inativação de Usuário
9º - 'Recebido' = 1
...
13º - CPF captado: 300.***.***-09 | Colaborador: Fulano de Tal Exemplo | CNPJ loja: 11222333000181
...
26º - Nome conferido com o chamado
27º - Clicando em 'Inativar Pessoa'
28º - Clicando em 'Sim'
29.1 - Pessoa inativada com sucesso -> passo 30
30º - FIM - processo finalizado: pessoa inativada
```

Exemplo de log no **modo API**:

```
0º - Modo ativo: API + navegador (FECHAR_CHAMADO=resolver)
8º (API) - Buscando chamados do assunto 23 (NEW,IN_PROGRESS,AWAITING_ASSIGNEE)
8º (API) - 2 chamado(s) de inativação: 0 já assumido(s) pelo robô, 2 na Fila
9º (API) - Chamado escolhido: #3030 (na Fila, aberto em 2026-11-18T13:50:00Z)
1º - Abrindo navegador (msedge) - tentativa 1 de 3
...
12º - Clicando em 'Assumir' na tela do chamado #3030
12º - API confirma: chamado #3030 assumido pelo robô
13º - CPF captado (origem: api): 200.***.***-94 | Colaborador: ... | CNPJ loja: 11222333000181
...
29.1 - Pessoa inativada com sucesso -> passo 30
30º - Interação 9812 registrada; chamado #3030 resolvido
31º - Conclusão não solicitada (FECHAR_CHAMADO=resolver)
32º - FIM - processo finalizado: pessoa inativada (FECHAR_CHAMADO=resolver)
```

---

## 11. Estrutura do projeto

```
Sentinela_Sults/robo/
├── agente_inativacao_sults.py   # o robô (todos os passos)
├── sults_api.py                 # (v3.0) cliente da API v2 do SULTS
├── ferramentas/
│   └── descobrir_ids.py         # (v3.0) mostra category.id / assigneeUser.id de um chamado
├── tests/
│   └── test_sults_api.py        # (v3.0) testes (sem acessar a SULTS): python -m unittest
├── docs/API_SULTS.md            # referência da API do SULTS
├── executar_agente.bat          # atalho (usa o ..\.venv do projeto)
├── requirements.txt             # dependências Python
├── .env                         # usuário/senha e parâmetros (NÃO versionar)
├── .env.example                 # modelo do .env, sem dados reais
├── README.md                    # este documento
├── LEIA-ME.md                   # atalho para este README
├── logs/                        # criado automaticamente
└── prints/                      # criado automaticamente
```

Organização do código (`agente_inativacao_sults.py`):

| Bloco | Conteúdo |
|---|---|
| Configuração | Leitura do `.env` e dicionário `SELETORES` |
| Utilitários | Funções `primeiro_visivel`, `botao_exato`, `ler_contador`, `cpf_valido`, `print_tela` |
| `assumir_na_fila` | Passo 12, executado na Fila |
| `captar_dados_chamado` | Passo 13 |
| `armazenar_rastreio` / `finalizar_rastreio` | Passo 14 e registro do resultado final |
| `inativar_pessoa` | Passos 15 a 29 |
| `ciclo` | Passos 2 a 29 (modo navegador, inalterado) |
| `modo_ativo` / `buscar_chamado_api` | **(v3.0)** Passo 0 e passos 8–9 pela API |
| `assumir_chamado_api` / `captar_dados_api_ou_tela` | **(v3.0)** Passos 12 e 13 no modo API |
| `registrar_no_chamado_api` | **(v3.0)** Passos 30 e 31 |
| `ciclo_api` | **(v3.0)** Passos 2 a 31 no modo API |
| `executar` | Passo 0, escolha do modo, passo 1, repetição do 29.2 e passo 32 |

---

## 12. Manutenção: quando a SULTS mudar de layout

Todos os botões e campos ficam no dicionário **`SELETORES`**, no início do script. O robô testa cada seletor da lista, em ordem, e usa o primeiro que estiver visível.

Se o log disser `Elemento não encontrado: <nome>`:

1. Abra a tela na SULTS, clique com o botão direito no botão → **Inspecionar**.
2. Copie um atributo estável (`title`, `id`, `name` ou o texto do botão).
3. Adicione um seletor novo no **início** da lista correspondente em `SELETORES`.

Exemplos: `"[title='Unidades']"`, `"button:has-text('Verificar CPF')"`, `"input[name='cpf']"`.

---

## 13. Solução de problemas

| Sintoma | Causa provável / solução |
|---|---|
| "No Python interpreter configured" (PyCharm) | Clique em "Create a virtual environment using requirements.txt" |
| "Preencha SULTS_USUARIO e SULTS_SENHA" | Falta o `.env` ou ele está vazio |
| "Login não concluído" | Usuário ou senha errados no `.env` |
| `Elemento não encontrado: ...` | Mudança de layout. Veja a seção 12 e o print `*_erro.png` |
| `Elemento não encontrado: ícone Chamados` (print mostra a tela **Home**) | Corrigido na v2.1: o robô espera a Home carregar e clica em "Aplicativos" de novo, até 3 vezes. Se ainda assim falhar, abre Chamados pelo endereço `SULTS_URL_CHAMADOS` |
| Erro `KeyboardInterrupt` / `TargetClosedError` ao fechar | Só aparecia ao fechar o Edge ou apertar Ctrl+C no final. Corrigido na v2.1 (encerra sem erro) |
| Chamados de outros assuntos aparecendo em "Recebido" do usuário do robô | Comportamento esperado do passo 11.2 ("Assumir" e voltar ao 8º). Repasse esses chamados com "Trocar responsável" |
| "Limite de N voltas (11.2 -> 8) atingido" | A Fila tinha mais de `MAX_VOLTAS` chamados de outros assuntos. Rode de novo ou aumente `MAX_VOLTAS` |
| "PARADA - Nome divergente" | O nome do chamado difere do cadastro. Confira e trate manualmente |
| "PARADA - CPF do colaborador não encontrado no chamado" | Corrigido na v3.2: a SULTS passou a desenhar o chamado dentro de web components (shadow DOM), que a leitura antiga não enxergava. Se voltar a aparecer, confira se o chamado tem o campo "CPF do colaborador" |
| Um chamado com problema era escolhido em toda execução e travava os demais | Corrigido na v3.2: chamados cuja última tentativa parou (`parada`, `erro`, `nao_confirmado`) vão para o fim da fila. Devolva-o ao solicitante pelo painel (*Pedir correção*) |
| "PARADA - CPF inválido no chamado: 400.\*\*\*.\*\*\*-08 (dígitos verificadores não conferem)" | O CPF digitado no chamado está errado. Peça a correção ao solicitante (no painel: *Pedir correção ao solicitante*, que devolve o chamado como *Aguardando solicitante*) |
| "PARADA - Botão 'Assumir' do chamado #N não encontrado na Fila" (com o botão visível no print) | Corrigido na v3.2: a Fila é desenhada em web components (shadow DOM). Se voltar a acontecer, envie o `logs/diagnostico_fila_assumir_*.html` e o print `*_sem_assumir_na_fila.png` |
| "11º - Nenhum chamado listado na Fila" com Fila > 0 | A lista não foi reconhecida. Envie o `logs/diagnostico_fila_*.html` gerado |
| "PARADA - CPF ... não está cadastrado" | O CPF do chamado não existe na SULTS. Peça a correção ao solicitante |
| "Inativação não confirmada após 3 tentativas" | A SULTS não mostrou o botão verde. Confira manualmente a pessoa |
| Edge não abre | Verifique se o Edge está instalado. Como alternativa, use `NAVEGADOR_CANAL=chrome` |
| `0º - Modo ativo: navegador (... vazio(s) no .env)` com `USAR_API=true` | Falta token, usuário ou categoria no `.env` (seção 6) |
| "A API recusou o token (401)" | Token errado, expirado ou de versão **v1**. Gere um token **v2** (seção 6.1) e cole sem `Bearer` |
| Avisos `nova tentativa em N s` | A API respondeu 429 (limite de 2 req/s) ou 5XX. O robô espera e repete sozinho. Se esgotar, termina com código 1 |
| "PARADA - Depois de 'Assumir', a API não mostra o robô como responsável" | Confira se `SULTS_API_USUARIO_ID` é mesmo o id do usuário do robô (`descobrir_ids.py`) |
| Código de saída **5** (`inativado_sem_fechar_chamado`) | A pessoa foi inativada, mas a API falhou ao registrar ou fechar o chamado. Feche-o manualmente; o erro está em `detalhe` |

---

## 14. Segurança e LGPD

- Senha e **token da API** só no `.env`. Eles nunca vão para o código, os logs ou o Git. O `sults_api.py` mantém o token apenas no cabeçalho HTTP e nunca o escreve em log, print ou mensagem de erro (há um teste para isso).
- A mensagem de encerramento (passo 30º) é a `MENSAGEM_ENCERRAMENTO`, visível ao solicitante (ou interna, com `ENCERRAMENTO_PRIVADO=true`), e **não** contém CPF.
- O CPF aparece **mascarado** nos logs, mas **completo** no `historico/rastreabilidade.csv`, que é o registro oficial. Restrinja o acesso à pasta `historico/`, que também está no `.gitignore`.
- O CPF aparece **mascarado** nos logs. Os prints podem mostrar dados pessoais, então mantenha a pasta `prints/` com acesso restrito e apague os prints antigos periodicamente.
- Recomenda-se um **usuário SULTS exclusivo para o robô**, com as permissões mínimas necessárias.
- Toda inativação fica registrada no log (chamado, CPF mascarado, nome e horário) para auditoria.

---

## 15. Limitações conhecidas e próximos passos

- **Modo navegador: o chamado não é finalizado na SULTS.** O processo termina com a pessoa inativada, mas o chamado continua aberto em "Recebido". Na próxima execução, o robô reencontra o mesmo chamado, vê que a pessoa já está inativa e finaliza de novo sem alterar nada. **Resolvido no modo API (v3.0)**, que registra a interação e resolve/conclui o chamado (passos 30º e 31º).
- **Modo API:** a confirmação do "Assumir" e a leitura do CPF pela timeline foram validadas com respostas simuladas e numa réplica das telas. Faça a primeira execução real com `MODO_TESTE=true` e `FECHAR_CHAMADO=nao` (seção 8).
- Um chamado por execução.
- Os seletores foram definidos a partir de prints e vídeo da SULTS. O fluxo completo foi validado numa réplica das telas. A **primeira execução real** deve ser feita em `MODO_TESTE=true`.
- **Etapa com IA (opção híbrida, planejada):** o Claude pode ler o texto do chamado e decidir casos fora do padrão (dados faltando, mais de um colaborador). Isso exige uma chave de API da Anthropic no `.env`.

---

## 16. Histórico de versões

| Versão | Mudanças |
|---|---|
| 1.0 | Passos 1–10: login, Chamados, Fila/Recebido e abertura do chamado |
| 1.1 | Novo passo "Aplicativos" e renumeração (1–11) |
| 1.2 | Leitura correta dos contadores quando a SULTS não mostra número (vale 0) |
| 1.3 | Ajuste de produção: "Aplicativos" após "Entrar" |
| 2.0 | Passos 12–29: Assumir, captar CPF, nova guia, Unidades → Colaboradores → Nova Pessoa → Verificar CPF → Editar → Inativar → Sim → conferência do botão verde, repetição limitada, travas de segurança, `MODO_TESTE` e este README |
| 2.1 | Espera a tela inicial carregar depois de "Entrar". Repete o clique em "Aplicativos" (passos 5 e 19) até o ícone aparecer. Endereço de apoio para Chamados. Encerramento sem erro ao fechar o Edge ou usar Ctrl+C |
| 2.2 | Nova sequência 8–12: com Fila ≠ 0, vai direto ao 11º na Fila e assume o chamado ali. Os passos 9 e 10 ficam só para quando a Fila está zerada ou sem chamado de inativação |
| 2.3 | Passo 11 com validação do enunciado do 1º chamado: 11.1 (inativação → 12º) e 11.2 (outro assunto → "Assumir" e volta ao 8º), com limite `MAX_VOLTAS` |
| 2.4 | CPF captado pelo rótulo do campo (DOM), sem pegar a data abaixo; normalização para 11 dígitos, com zero à esquerda; histórico em CSV; leitura da 1ª linha da lista pelo link do chamado, com espera e diagnóstico em HTML |
| 2.5 | Novo **passo 14**: armazenamento do nº do chamado e do CPF em `historico/rastreabilidade.csv` (uma linha por tratamento, com início, fim, tentativas e resultado). Os passos seguintes foram renumerados (15º a 30º) |
| **3.0** | **Modo híbrido API + navegador** (`USAR_API`): busca dos chamados pela API v2 (sem 11.2), "Assumir" no navegador com confirmação pela API, CPF pela timeline da API (com a tela como alternativa) e, com a garantia do 29.1, registro da inativação no chamado e fechamento pela API (novos passos 30º e 31º; o antigo 30º virou 32º). Novos: `sults_api.py`, `ferramentas/descobrir_ids.py`, `tests/test_sults_api.py`, variáveis `SULTS_API_*`/`FECHAR_CHAMADO`, colunas `modo`/`origem_cpf`/`interacao_id`/`chamado_fechado` na rastreabilidade e código de saída 5. Sem o token, o modo navegador continua idêntico |
| 3.1 | Projeto batizado de **Sentinela_Sults**: nome no README, no LEIA-ME, no início do log e na janela do `executar_agente.bat` |
| 3.2 | **Correções de produção (revisão de 27/11/2026):** leitura do CPF no chamado dentro dos web components da SULTS (shadow DOM), que causava "CPF do colaborador não encontrado"; CPF inválido vindo da API para na hora com mensagem clara (CPF mascarado + "peça a correção"); chamados que pararam vão para o fim da fila e não travam os demais; nova função `pedir_correcao_api` (devolve o chamado como *Aguardando solicitante*, respeita `MODO_TESTE`); testes em `tests/test_revisao.py`. **Passo 12 (Assumir na Fila):** a busca da linha do chamado e do botão "Assumir" (`JS_LINHA_DO_CHAMADO`, `JS_PRIMEIRA_LINHA`) passou a enxergar o shadow DOM, reconhecendo a estrutura real da SULTS (o "Assumir" é `<div class="custom-link btn">` e o nº é `<swc-link href=".../interacoes/N">`), com plano B pela posição do botão na tela (`clicar_assumir_por_posicao` / `botao_ou_texto`) e confirmação pela API em até 5 tentativas (erro do chamado #3088). Passos 15º a 29º **sem alteração** |
| 3.3 | **Abertura de chamados de criação de usuário** pela API (`abertura_chamados.py`, `POST /chamados/ticket/add`): um chamado "Solicitação de Criação de Usuário" por pedido da planilha, no modelo do formulário das lojas; sem duplicar (título com o nº do pedido + registro `historico/chamados_abertos.csv`); criação sem repetição automática em falha de rede/5XX (`ApiResultadoIncerto`); variáveis `CRIACAO_*`; testes em `tests/test_abertura_chamados.py`. Passos 15º a 29º **sem alteração** |
| 3.4 | **Cadastro real de colaboradores** pela API v2 (módulo Empresas): `cadastro_colaboradores.py`, métodos de unidades/cargos/colaboradores e `ApiSemPermissao` (403) em `sults_api.py`; e-mail só corporativo; código da loja pela coluna Unidade ID da Base SULTS; testes em `tests/test_cadastro_colaboradores.py`. Passos 15º a 29º **sem alteração** |
| 3.5 | **Cadastro de colaboradores pelas duas planilhas** (Forms e planilha do chamado do diretor): chamado por colaborador aberto antes e concluído depois do cadastro (`abertura_chamados.py encerrar`); na Planilha 2, nome, login e senha provisória publicados no chamado do diretor e resumo + conclusão dele (`concluir-origem`); senha nunca gravada; testes em `tests/test_encerramento_cadastro.py`. Passos 15º a 29º **sem alteração** |
| 3.6 | **E-mail corporativo dos colaboradores no cPanel** (`cpanel_api.py`): caixa `login@franquias.oticasdiniz.com.br` criada no encerramento do cadastro com a mesma senha provisória da SULTS, sem duplicar e sem usar login de outra pessoa; ação `listar-caixas`; testes em `tests/test_cpanel.py`. Passos 15º a 29º **sem alteração** |
| 3.7 | Painel: **senha provisória no padrão da planilha do diretor** (`DF@<ano>#` + 4 letras do primeiro nome, sem acento) e **planilha única de cadastros** (`painel/dados/Cadastros_SULTS.xlsx`, com login, e-mail e senha provisória de cada cadastro concluído em Produção). Robô: chamado de criação passa a ser aberto como **COMPANY_TO_ADMIN** com o id da unidade (o departamento 16 recusa ADMIN_TO_ADMIN: "não é do tipo admin para admin"); `aprender-unidades` junta a exportação da Base SULTS (Unidade ID por CNPJ, inclusive pessoas de várias lojas) aos chamados, cobrindo 996 de 1.007 lojas. Pedidos da **planilha do diretor** são abertos em nome de um usuário diretor (`CRIACAO_PLANILHA_SOLICITANTE_ID`, padrão 428 = diretor.teste) na unidade "oticas diniz" (`CRIACAO_PLANILHA_UNIDADE_ID`, padrão 1080), com o nome do diretor responsável lido do chamado em que a planilha chegou; sem login/senha (a API abre em nome do solicitante). Passos 15º a 29º **sem alteração** |
| 3.8 | Painel: tela de cadastro reorganizada em abas (fila, receber planilha com prévia, gerar e-mails, planilha de cadastros) e fonte base 16 px. Robô: comando **`criar-emails <caixas.csv>`** (id_pedido;nome;login;senha) cria caixas avulsas no cPanel, sem depender da API da SULTS; a criação da caixa virou a função `criar_caixa`, usada também no encerramento. `encerrar` aceita a coluna **`sem_chamado`** (cadastro direto: cria o e-mail e informa o diretor sem chamado do colaborador; registra a situação `sem_chamado`, que não impede abrir o chamado depois). Coluna **`informar_diretor`** (`0` = não publica login e senha no chamado do diretor); quando publica, envia a situação `IN_PROGRESS` (a SULTS exige situação em interação pública). Caixa já criada para o pedido com outro login é recusada. Novo **`cadastro_tela.py`** (cadastro pela tela da SULTS no Edge, em mapeamento: passos `abrir_cadastro`, `buscar_cpf`, `preencher_pessoa`, `vincular_unidade`, `criar_login`, `salvar`, `confirmar`; o que não estiver mapeado volta `nao_mapeado`, código 6; `verificar-login` confere o login de verdade) e **`ferramentas/gravar_tela_cadastro.bat`** (grava um cadastro com o gravador do Playwright, já logado; gravações em `mapeamento/`, fora do git). A SULTS recusa navegador sem janela: use `HEADLESS=false`. Passos 15º a 29º **sem alteração** |
| 3.9 | **`cadastro_tela.py` mapeado** a partir da gravação e dos 19 prints (`docs/telas/Cadastro_Colaboradores`): + Nova Pessoa (`/pessoa/i/novo/2`) > CPF > Verificar CPF > Nome, Email, Celular > Empresa pelo CNPJ > Qualificação > Cargo > Visão > Usuário do Login > Senha manual > Salvar; o id da pessoa sai do endereço `/pessoa/i/editar/rapido/2/<id>`. CPF já existente na SULTS volta `ja_existe` com nome e código e `origem=sults`, sem alterar nada (o painel trata como pendência). Loja, cargo ou visão inexistentes e campos recusados voltam `invalido`, sem salvar. Cargo da planilha casado com a lista da SULTS (`escolher_cargo`). Novas validações: celular (10/11 dígitos) e e-mail. Coluna opcional `qualificacao`; `CADASTRO_VISAO_PADRAO` no `.env`. Passos 15º a 29º **sem alteração** |
| 3.9.1 | **Busca da Empresa pelo CNPJ corrigida** (prints 11_A a 11_E): o robô clicava no 1º botão do diálogo, que é o X de fechar, e todos os cadastros paravam em "loja não encontrada". Agora usa a caixa `empresa-global-filter-input`, a lupa ao lado dela, espera a lista inicial ser trocada pelo resultado e confirma clicando na opção (círculo à direita). Mais de uma loja no resultado: `invalido` com os nomes. Passos 15º a 29º **sem alteração** |
| 3.10 | **Inativação só pelo CPF, opcional**: o painel ganhou a chave *Conferir o nome do colaborador* e passa `CONFERIR_NOME` ao robô em cada execução (atender chamados, CPFs conferidos e robô original). O robô não mudou: a conferência do 26º já respeitava `CONFERIR_NOME`. Passos 15º a 29º **sem alteração** |
| 3.11 | **Chamados "Aguardando solicitante"**: com `INCLUIR_AGUARDANDO_SOLICITANTE=true` (ou a chave do painel), a busca da API inclui `AWAITING_REQUESTER`. No 13º, o CPF escrito em texto livre numa resposta pública do solicitante (depois do formulário, não do robô) passa a valer sobre o do formulário (`sults_api.respostas_com_cpf`, `cpf_da_resposta`); dois CPFs na mesma resposta = parada. Passos 15º a 29º **sem alteração** |
| 3.12 | **Exclusão do e-mail do colaborador na inativação e planilha definitiva** (`inativacao_email.py`). Depois da garantia do 29.1, o robô **lê** a página da pessoa que ficou aberta (CPF, nome, e-mails, login) e, com `EMAIL_INATIVACAO=excluir`, exclui a caixa no cPanel (`cpanel_api.excluir_caixa`, `Email/delete_pop` sem `flags`: apaga as mensagens). Travas: CPF da página = CPF do chamado; uma única caixa do domínio; caixa existe antes e some depois; MODO_TESTE só informa. Toda inativação em Produção grava uma linha em `historico/Inativacoes_SULTS.xlsx` (chamado, data da inativação e da exclusão, colaborador, solicitante lido pela API, operador, rastreio); com o Excel aberto, a linha fica em `.pendentes.csv` e entra na próxima gravação. Ligado nos 4 fluxos (robô original tela/API, Atender chamados, CPFs conferidos). Passos 15º a 29º **sem alteração** |
| 3.14 | **Chamados de criação de usuário** (`criacao_usuario.py`): `listar` (assunto 9, Fila/recebidos/aguardando, campos do formulário e CPF corrigido na resposta), `atender <csv>` (caminho novo: assume na Fila, `cadastro_tela.cadastrar` na mesma janela, `abertura_chamados.criar_caixa` com a mesma senha, resposta pública com usuário, e-mail e senha e encerramento conforme `FECHAR_CHAMADO`; Teste não assume, não salva, não cria e não responde; CPF existente na tela = `ja_existe`; registro sem senha em `historico/criacao_atendidos.csv`) e `devolver <chamado> <msg>` (Aguardando solicitante). Caminho **já cadastrado** (`caminho=existente`, prints 7_A a 7_F): nova senha pela tela (Alterar Senha > Definir Senha Manualmente > Salvar) e `cpanel_api.alterar_senha` (ou criação da caixa) com a mesma senha; pessoa inativa é reativada antes (**Ativar Pessoa**, print 7_G, conferido pelo botão *Inativar Pessoa*; no Teste não clica); outra loja, sem login ou CPF diferente = `conferir`, sem alterar nada. **`base_sults.py exportar`**: Base SULTS pela API v1 (`SULTS_API_TOKEN_V1`; `/v1/pessoas` e `/v1/empresas`, só leitura) com abas Pessoas e Diretores. **`mensagem_acesso.py`**: modelo WhatsApp de liberação de acesso (coluna `mensagem=whatsapp` no CSV; `MENSAGEM_TELEFONE_SUPORTE` no `.env`, obrigatório, e `MENSAGEM_ATENDENTE`, opcional; sem o telefone, volta à mensagem padrão). **`cpanel_api.alterar_senha`** (`Email/passwd_pop` por POST, validado com caixa descartável). Passos 15º a 29º **sem alteração** |
| 3.13 | **Inativar (suspender) o e-mail**, como alternativa à exclusão: `EMAIL_INATIVACAO=suspender` chama `cpanel_api.suspender_caixa` (`Email/suspend_login`, `suspend_incoming`, `suspend_outgoing`) e confere em `Email/list_pops_with_disk` (`cpanel_api.suspensao`) que acesso e recebimento ficaram suspensos; caixa já suspensa não é suspensa de novo. Mesmas travas da exclusão. `excluir_email` virou `tratar_email` (o nome antigo continua). Planilha: colunas *Ação no e-mail*, *Data da ação no e-mail* e *E-mail tratado* (planilha da v3.12 é migrada na próxima gravação). Validado no cPanel real com caixa descartável. Passos 15º a 29º **sem alteração** |
