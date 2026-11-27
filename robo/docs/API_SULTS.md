# API do SULTS: referência organizada

Material de apoio do projeto **Agente automação inativação usuários**. Ele organiza os trechos de documentação recebidos (Partes 1, 2 e 3) e as páginas oficiais relacionadas, consultadas em 24/11/2026 em `https://developers.sults.com.br`.

> **Resumo para este projeto:** a API v2 consegue **encontrar** os chamados de inativação, **registrar interações** e **concluir** o chamado. A API **não** tem endpoint para **inativar pessoa**, nem para **assumir** chamado. Por isso, os passos de inativação (15º a 29º) continuam no navegador.

---

## 1. Regras gerais

| Item | v1 | v2 |
|---|---|---|
| Servidor | `https://api.sults.com.br` | `https://api.sults.com.br` |
| Autenticação | Cabeçalho `Authorization: <token>` | Cabeçalho `Authorization: <token>` |
| Prefixo `Bearer` | **Não** usar | **Não** usar |
| Onde gerar o token | Segurança > API > Gestão de Tokens **v1** | Segurança > API > Gestão de Tokens **v2** |
| Token de uma versão vale na outra? | Não (401) | Não (401) |
| Limite | 2 requisições/s por IP | 2 requisições/s por IP |
| Paginação | `start` e `limit` (máx. 100) | `page` começando em `0` (até 100 por página). Incremente até vir **lista vazia** |
| Formato da resposta | JSON | JSON (array direto, sem envelope) |
| Datas | UTC ISO 8601 | UTC ISO 8601 (`2026-10-05T12:10:27Z`). Datas puras em `yyyy-MM-dd` |
| Corpo das requisições | — | `Content-Type: application/json;charset=UTF-8` |

**Fuso horário:** a SULTS trabalha em **UTC**. Brasília é UTC−3. "Chamados abertos em 24/11/2026" (horário de Brasília) corresponde a `openedAfter=2026-11-24T03:00:00Z` e `openedBefore=2026-11-25T02:59:59Z`.

### Erros (todas as rotas)

| HTTP | Significado | O que fazer |
|---|---|---|
| 200 | Sucesso | — |
| 400 | Dado inválido. A API aponta **um campo por vez** | Corrigir o campo indicado e reenviar |
| 401 | Token ausente ou inválido. Corpo: `{"error": "Acesso não autorizado."}` | Conferir o token v2 e o cabeçalho. **Não** repetir automaticamente |
| 404 | Recurso inexistente ou recurso desabilitado | Não repetir sem corrigir |
| 429 | Limite de 2 req/s excedido. Corpo em **HTML**, sem `Retry-After` | Esperar 1 s, 2 s, 4 s, 8 s… Não fazer parse do corpo |
| 5XX | Falha do servidor | Repetir com espera crescente. Se persistir, acionar o suporte |

Corpo padrão de erro: `{"error": "mensagem em português"}`. **Decida pelo status HTTP**, nunca pelo texto da mensagem, que pode mudar.

---

## 2. Chamados (API v2): o que importa para o agente

### 2.1 Listar chamados (Parte 1)

`GET /api/v2/chamados/ticket/list`

| Filtro | Tipo | Exemplo | Observação |
|---|---|---|---|
| `id` | inteiro | `2694` | Um chamado específico |
| `status` | texto | `NEW,IN_PROGRESS` | Sem o filtro, traz só os **abertos** (`NEW`, `IN_PROGRESS`, `AWAITING_REQUESTER`, `AWAITING_ASSIGNEE`) |
| `direction` | texto | `COMPANY_TO_ADMIN` | Veja a tabela de direção |
| `requesterUserId` | inteiro | `63` | Solicitante |
| `assigneeUserId` | inteiro | `55` | Responsável. Use o id do usuário do robô para listar o "Recebido" dele |
| `companyId` | inteiro | `12` | Unidade |
| `categoryId` | inteiro | `23` | **Assunto**. É o filtro ideal para "Solicitação de inativação de Usuário" |
| `openedAfter` / `openedBefore` | data-hora UTC | `2026-11-24T03:00:00Z` | Data de abertura |
| `resolvedAfter` / `resolvedBefore` | data-hora UTC | | Data de resolução |
| `closedAfter` / `closedBefore` | data-hora UTC | | Data de conclusão |
| `lastUpdatedAfter` / `lastUpdatedBefore` | data-hora UTC | | Para sincronização incremental |
| `page` | inteiro | `0` | Paginação |

**Campos da resposta (cada chamado):**

| Campo | Exemplo | Uso no agente |
|---|---|---|
| `id` | `2694` | Nº do chamado (rastreabilidade) |
| `subject` | `"Solicitação de inativação de Usuário"` | Título |
| `category` | `{id, name}` | Assunto. O `id` é o `categoryId` usado no filtro |
| `requesterUser` | `{id, name}` | Quem pediu (ex.: "diretor teste") |
| `assigneeUser` | `{id, name}` | Responsável. Vazio = chamado ainda na **Fila** |
| `company` | `{id, name}` | Unidade solicitante |
| `inboundDepartment` | `{id, name}` | Departamento de destino (ex.: Tecnologia) |
| `collaborators`, `tags` | `[]` | Apoios e etiquetas. Formato dos itens ainda não documentado |
| `direction` | `COMPANY_TO_ADMIN` | Direção |
| `openedAt`, `originalDueDate`, `dueDate`, `firstResponseAt`, `lastUpdatedAt` | data-hora UTC | Prazos e histórico |
| `status` | `NEW` | Situação |
| `type` | `STANDARD` | Origem do chamado |

### 2.2 Timeline do chamado (interações)

`GET /api/v2/chamados/ticket/timeline-event/list?ticketId=2694`

Retorna a lista de eventos do chamado. Cada evento tem `createdAt`, `user {id, name}` e `type`:

| `type` | Significado | Campos extras |
|---|---|---|
| `COMMENT` | Interação | `comment {id, messageHtml, attachments[], private}` |
| `COMMENT_WITH_STATUS` | Interação com troca de situação | `comment` e `status` |
| `ASSIGNEE_CHANGED` | Mudança de responsável (assumir/trocar) | Não documentados |
| `CATEGORY_CHANGED` | Mudança de assunto | `previousCategory`, `newCategory` |
| `DUE_DATE_CHANGED` | Mudança de prazo | `dueDate {previous, new}` |
| `COLLABORATOR_ADDED` / `REMOVED` / `AUTO_ADDED` | Apoios | `collaborator` (parcialmente documentado) |
| `TICKET_CLOSED` | Conclusão | `satisfactionRating`, `satisfactionComment` |

> ⚠️ **Ponto a testar:** a documentação **não diz** se a mensagem de abertura, onde ficam "CNPJ da loja", "Nome completo do colaborador" e "CPF do colaborador", aparece na timeline. Se aparecer, o CPF pode ser lido do `messageHtml` sem abrir a tela. Precisa ser confirmado com uma chamada real ao chamado #2694.

### 2.3 Adicionar interação

`POST /api/v2/chamados/ticket/comment/add`

```json
{
  "ticketId": 2694,
  "actionUserId": 55,
  "messageHtml": "<p>Usuário inativado pelo robô em 24/11/2026 10:15. Rastreio: 20261124-101530-2694</p>",
  "private": true,
  "status": "RESOLVED"
}
```

- `actionUserId` é o id do usuário que aparece como autor (o usuário do robô).
- `status` (opcional): `NEW`, `IN_PROGRESS`, `AWAITING_REQUESTER`, `AWAITING_ASSIGNEE` ou `RESOLVED`. **`CLOSED` não é aceito.**
- Resposta: `{"id": 9812}`, o código da interação.

### 2.4 Concluir chamado

`PUT /api/v2/chamados/ticket/conclude`

```json
{ "ticketId": 2694, "actionUserId": 55 }
```

Opcionais: `satisfactionRating` (1 a 5) e `satisfactionComment` (só vale com a nota). Resposta 200 sem corpo.

### 2.5 Outros endpoints de Chamados v2 (sem detalhes lidos)

Criar chamado, Adicionar/Remover apoio, Adicionar/Remover etiqueta e Editar prazo. As páginas ficam em `https://developers.sults.com.br/v2/api-reference/chamados/`.

### 2.6 O que **não** existe na API (até a data da consulta)

| Necessidade do agente | Situação |
|---|---|
| **Assumir** chamado (botão "Assumir" da Fila) | Sem endpoint. Continua no navegador |
| **Inativar pessoa** (botão "Inativar Pessoa") | Sem endpoint (v1 nem v2). Continua no navegador |
| Buscar pessoa por **CPF** | Sem filtro. A v1 lista colaboradores **ativos** (`GET /v1/pessoas`, campo `cpf` sem máscara), e daria para filtrar no programa |
| Listar **assuntos** (categoryId) e departamentos | Sem endpoint. O `categoryId` sai do campo `category.id` de um chamado já existente |

---

## 3. Códigos (dicionário de Chamados v2)

**Situação (`status`)**

| Valor | Na tela da SULTS |
|---|---|
| `NEW` | Novo |
| `IN_PROGRESS` | Andamento |
| `AWAITING_REQUESTER` | Ag. Solicitante |
| `AWAITING_ASSIGNEE` | Aguardando responsável |
| `RESOLVED` | Resolvido |
| `CLOSED` | Concluído |

**Direção (`direction`)**

| Valor | Significado |
|---|---|
| `ADMIN_TO_ADMIN` | Administrador para administrador |
| `COMPANY_TO_ADMIN` | Unidade para administrador (o caso dos pedidos das lojas) |
| `ADMIN_TO_COMPANY` | Administrador para unidade |

**Origem do chamado (`type`)**

| Valor | Significado |
|---|---|
| `STANDARD` | Padrão |
| `BROADCAST` | Chamado em massa |
| `MODULE_EXPANSAO_DEAL` | Negócio do módulo Expansão |
| `MODULE_IMPLANTACAO_PROJECT` / `_TASK` | Projeto ou tarefa do módulo Implantação |
| `MODULE_PROJETOS_PROJECT` / `_TASK` | Projeto ou tarefa do módulo Projetos |
| `MODULE_HELPDESK_CHAT` | Módulo Helpdesk |

---

## 4. Compras v2 (Partes 2 e 3): fora do escopo deste agente

Esses trechos tratam do módulo de **Compras** e não são usados na inativação de usuários. Ficam registrados para referência.

### 4.1 Listar produtos

`GET /api/v2/compras/product/list`

Filtros: `id`, `referenceCode`, `barcode`, `active`, `categoryId`, `supplierId`, `saleableAfter`, `saleableBefore` (datas `yyyy-MM-dd`) e `page`.

Campos da resposta: `id`, `name`, `barcode`, `referenceCode`, `category {id, name}`, `supplier {id, name, legalName, active}`, `saleableDate`, `inventoryScope`, `active`, `variation[] {id, name, active, index, option[]}`, `image[] {id, name, url, fileLength}`, `shortDescription` e `htmlDescription`.

> Observação: os exemplos de erro 404 e 5XX da Parte 3 repetem o texto do 400 ("Campo supplierId…"). É um exemplo genérico da documentação, não a mensagem real desses erros.

### 4.2 Dicionário de Compras

| Campo | Valores |
|---|---|
| `status` do pedido | `OPEN` (aberto), `CONCLUDED` (concluído), `CANCELED` (cancelado). Para listar cancelados, use `canceled=true` |
| `status` de venda do preço | `ENABLED_SALE`, `DISABLED_SALE` |
| `inventoryScope` | `ON_PRODUCT`, `ON_VARIANT`, `ON_PRODUCT_ASSORTMENT`, `ON_PRODUCT_ASSORTMENT_VARIANT` |
| Etapas do pedido | Configuráveis por operação. Consulte pelo endpoint de etapas |

---

## 5. Como a API pode entrar no agente (proposta)

| Passo atual (navegador) | Com a API | Ganho |
|---|---|---|
| 1º a 10º: abrir Edge, login, Chamados, contadores Fila/Recebido | `GET ticket/list?categoryId=<inativação>&status=NEW,IN_PROGRESS` | Sem depender de tela, contadores ou "Aplicativos". Os erros de layout dessa parte somem |
| 11º: validar o enunciado do 1º chamado | O filtro `categoryId` já traz só inativações | Não precisa assumir chamados de outros assuntos (11.2) |
| 12º: Assumir | **Continua no navegador** (sem endpoint) | — |
| 13º: captar o CPF | `GET timeline-event/list?ticketId=` (**a confirmar** se traz o formulário) | Leitura mais estável, sem tela |
| 14º: rastreabilidade | Igual, com o `id` do chamado vindo da API | — |
| 15º a 29º: inativar pessoa | **Continua no navegador** (sem endpoint) | — |
| Novo, depois do 29.1 | `POST comment/add` (interação privada com o id de rastreio, `status: RESOLVED`) e, se desejado, `PUT ticket/conclude` | **Fecha o chamado automaticamente**, resolvendo a limitação de o chamado ficar aberto |

**Pré-requisitos para usar a API:**

1. Um **token v2** gerado por um administrador em Segurança > API > Gestão de Tokens v2. Ele vai no `.env` como `SULTS_API_TOKEN` (nunca no código).
2. O **id do usuário do robô** (`actionUserId`), que pode ser obtido pelo `assigneeUser.id` de um chamado assumido por ele.
3. O **`categoryId`** do assunto "Solicitação de inativação de Usuário", obtido pelo `category.id` do chamado #2694.
4. Respeitar o limite de 2 req/s: uma pausa de 0,5 s entre chamadas e espera crescente no 429.

---

## Fontes

- Partes 1, 2 e 3 recebidas (Listar chamados v2, Dicionário Compras v2, Listar produtos)
- https://developers.sults.com.br/llms.txt
- https://developers.sults.com.br/v2/api-reference/chamados/listar-timeline-de-chamado.md
- https://developers.sults.com.br/v2/api-reference/chamados/adicionar-interacao-no-chamado.md
- https://developers.sults.com.br/v2/api-reference/chamados/concluir-chamado.md
- https://developers.sults.com.br/v2/dicionario/chamados.md
- https://developers.sults.com.br/v1/api-reference/unidades/listar-colaboradores.md
