# Análise das APIs do SULTS para o Sentinela_Sults

Análise dos 36 documentos desta pasta, mais 5 páginas oficiais que faltavam (vínculos e cargos), cruzada com o que o
Sentinela_Sults já faz. Data: 28/11/2026.

## 1. Resumo executivo

| Tema | Conclusão |
|---|---|
| **Chamados (API v2)** | Funcionando com o nosso token. Já usamos listar, timeline, interação, concluir e criar. Ainda não usamos etiquetas, apoios, prazo e varredura incremental (`lastUpdatedAfter`) |
| **Empresas (API v2)** | Os documentos permitem buscar a loja pelo CNPJ, criar colaborador, criar/inativar **vínculo** e listar cargos. **Teste real em 28/11/2026: o módulo respondeu 502/404 para a nossa rede.** Precisa ser liberado pela SULTS antes de qualquer implementação |
| **Inativar pessoa pela API** | **Não existe.** Há apenas **inativar vínculo** (pessoa × unidade). O botão "Inativar Pessoa" da tela continua sem equivalente; os passos 15º a 29º do robô seguem pelo navegador |
| **Buscar pessoa por CPF (v2)** | A listagem de colaboradores da v2 **não traz CPF** e não filtra por CPF. Só a v1 (`GET /v1/pessoas`, token v1) traz o CPF, e apenas de pessoas ativas |
| **Assumir chamado pela API** | Continua sem endpoint (não há troca de responsável). Segue pelo navegador |

## 2. Regras gerais da API v2 (valem para tudo)

| Regra | Valor | Situação no projeto |
|---|---|---|
| Base | `https://api.sults.com.br/api/v2/<módulo>`: `chamados`, `empresa`, `empresa-adm`, `attachment` | `sults_api.URL_PADRAO` |
| Autenticação | `Authorization: <token v2>` **sem** `Bearer`; token da Gestão de Tokens v2 (o v1 não serve) | Atendido |
| Corpo | `Content-Type: application/json;charset=UTF-8` em POST/PUT | Atendido |
| Limite | 2 requisições/s por IP; 429 vem em **HTML** e sem `Retry-After` | Pausa de 0,5 s + espera 1-2-4-8 s |
| Paginação | `page` começa em 0; array direto; até 100 por página; parar na página vazia | `listar_chamados` |
| Datas | carimbo em UTC ISO 8601 (`2026-05-20T02:37:52Z`); datas simples `yyyy-MM-dd` | Atendido |
| Máscaras | CNPJ, CEP e telefone **só dígitos** | Atendido |
| Erros | Decidir **pelo status**, nunca pelo texto. 400/404 não repetem; 401 é configuração; 429/5xx repetem com espera | Atendido. A criação de chamado não repete 5xx (evita duplicar) |
| Erros em Empresas | Corpo `{"error", "dateTime"}` em inglês; também **403** (sem permissão no módulo) e **405** | **A tratar** (ver 5.4) |
| Sem sandbox | Toda chamada atinge dados reais | Modo Teste do robô/painel |
| Sem webhooks | Varredura (polling); Chamados aceita `lastUpdatedAfter` | **A usar** (ver 5.3) |
| Permissão do token | Hoje o token v2 acessa todos os endpoints (controle por token está no roadmap) | Guardar o token só no `.env` |

## 3. Catálogo dos endpoints (o que serve ao projeto)

### 3.1 Chamados

| Método e caminho | Para quê | Uso no Sentinela_Sults |
|---|---|---|
| `GET /chamados/ticket/list` | Listar com filtros: `status`, `direction`, `requesterUserId`, `assigneeUserId`, `companyId`, `categoryId`, `opened/resolved/closed/lastUpdated After/Before` | **Em uso** (fila de inativação, classificação, sem duplicar) |
| `GET /chamados/ticket/timeline-event/list?ticketId=` | Interações e eventos (CPF do formulário vem em `comment.messageHtml`) | **Em uso** (leitura do CPF) |
| `POST /chamados/ticket/add` | Abrir chamado → `{"id"}` | **Em uso** (criação de usuário, v3.3) |
| `POST /chamados/ticket/comment/add` | Interação + `status` opcional (`CLOSED` não é aceito) → `{"id"}` | **Em uso** (resposta, Resolvido, devolver ao solicitante) |
| `PUT /chamados/ticket/conclude` | Concluir; avaliação opcional (1 a 5) | **Em uso** |
| `POST /chamados/ticket/tag/add` · `DELETE …/tag/remove` | Etiqueta no chamado (`tagId`) | **Oportunidade**: marcar "Sentinela" nos chamados tratados |
| `POST /chamados/ticket/collaborator/add` · `DELETE …/remove` | Apoio no chamado | **Oportunidade**: chamar uma pessoa quando o robô para |
| `PUT /chamados/ticket/duedate/edit` | Alterar prazo | **Oportunidade**: estender o prazo ao devolver ao solicitante |

### 3.2 Empresas: unidades, colaboradores e vínculos

| Método e caminho | Para quê | Uso possível |
|---|---|---|
| `GET /empresa/company/list` | Unidades com `registrations` (`BR_CNPJ`), grupos e situação | **CNPJ → `companyId`**: substitui o "aprender unidades" pelos chamados antigos |
| `GET /empresa/user/list` | Colaboradores com `affiliations` (id do vínculo, unidade, cargo, tipo, ativo). Filtros: `active`, `companyId`, `jobTitleId`, `createdAfter`. **Sem CPF** | Conferir vínculos ativos de uma pessoa |
| `POST /empresa/user/add` | Criar colaborador com vínculo: `name`, `cpf`, `emails`, `phones` (≥1 celular), `affiliation{companyId, jobTitleId, type}` | **Criação de usuário real** (hoje o painel simula), só o cadastro da pessoa |
| `PUT /empresa/user/edit` | Editar dados (nome, CPF, e-mails, telefones…). Não tem campo de ativo/inativo | Corrigir cadastro |
| `GET /empresa/config/job-title/list` | Cargos (`id`, `name`, `active`). Filtros `id`, `active` (padrão só ativos), `page` | Regra cargo do formulário → `jobTitleId`. **Já usado** pelo botão *Buscar cargos na SULTS* (`cargos_sults.csv`) |
| `POST /empresa/user/affiliation/add` | Novo vínculo (pessoa × unidade × cargo × tipo) | **"Mudei de loja ou de cargo"** |
| `PUT /empresa/user/affiliation/edit` | Trocar cargo/tipo do vínculo: `{id (do vínculo), jobTitleId?, type?}`; só os campos enviados mudam. 200 sem corpo; 404 também para vínculo com a empresa principal | **"Mudei de cargo"** (o `id` vem de `affiliations` em `user/list`) |
| `PUT /empresa/user/affiliation/inactivate` · `…/activate` | Inativar/ativar **um vínculo** | Mudança de loja; possível apoio à inativação (ver 4) |
| `GET/PUT /empresa/company/custom-field/…`, `…/form/…`, `/company/add`, `/company/edit`, grupos | Campos adicionais, formulários, cadastro e grupos de unidades | Fora do escopo atual |

### 3.3 Outros

| Documento | Observação |
|---|---|
| `GET /v1/pessoas` (v1) | Único que traz **CPF**; só pessoas ativas com vínculo ativo; paginação `start`/`limit`; **exige token v1** |
| Upload (`/attachment/upload`) | Arquivo em `multipart/form-data` → id válido por 1 hora, até 100 disponíveis. Hoje só a importação de checklist aceita anexos; **chamados não recebem anexos pela API** |

## 4. Limites que afetam o processo de inativação

1. **Não há "Inativar Pessoa" na API.** A tela inativa a pessoa inteira; a API inativa vínculos com unidades. Não está
   documentado se inativar todos os vínculos deixa a pessoa inativa (`active=false`) nem se bloqueia o acesso.
2. **CPF → pessoa**: a v2 não devolve CPF. Para achar a pessoa pelo CPF seria preciso o token v1 (`/v1/pessoas`) ou
   uma varredura com conferência por nome, que é frágil.
3. **Regra do projeto**: os passos 15º a 29º não podem ser alterados. Qualquer uso de vínculos na inativação deve ser
   um **complemento opcional e desligado por padrão**, nunca uma troca dos passos atuais.

**Conclusão:** a inativação continua pelo navegador. A API de vínculos serve para mudança de loja/cargo e, depois de
validada com a SULTS, como conferência ou complemento.

## 5. Plano de implementação recomendado

| # | Item | Depende de | Esforço | Valor |
|---|---|---|---|---|
| 5.1 | **Liberar o módulo Empresas** para a rede/token (abrir pedido em ajuda.sults.com.br informando o 502 em `/empresa/company/list`, com o `dateTime`) | SULTS | — | Destrava 5.5 a 5.7 |
| 5.2 | **Etiqueta "Sentinela_Sults"** nos chamados criados/tratados pelo robô (`tag/add`) | Criar a etiqueta na SULTS e anotar o `tagId` | Baixo | Rastreio na própria SULTS |
| 5.3 | **Varredura incremental** de chamados com `lastUpdatedAfter` + `status` com todas as situações (painel e classificação) | — | Baixo | Menos chamadas e telas mais rápidas |
| 5.4 | **Erros do módulo Empresas** no cliente: 403 (`ApiSemPermissao`), 405 e leitura do `dateTime` para o suporte | — | Baixo | Mensagens claras |
| 5.5 | **CNPJ → `companyId`** via `company/list` (cache diário), substituindo o "aprender unidades"; habilita `COMPANY_TO_ADMIN` em todas as lojas | 5.1 | Baixo | Chamados em nome da loja |
| 5.6 | **Mudança de loja/cargo pela API** (fila "Mudei de loja ou de cargo"): `affiliation/add` + `affiliation/inactivate` | 5.1 + `jobTitleId` por cargo | Médio | Elimina trabalho manual |
| 5.7 | **Cadastro de colaborador pela API** (`user/add`) na criação de usuário, mantendo o login/visão de acesso como hoje | 5.1 + confirmar com a SULTS se a "Pessoa" da API é a mesma da tela de acesso | Médio | Criação real em vez de simulada |
| 5.8 | **Prazo e apoio**: estender o prazo ao devolver ao solicitante; adicionar apoio quando o robô parar | Ids de usuário/departamento | Baixo | Menos chamados esquecidos |

### Perguntas para o suporte da SULTS

1. Liberação do módulo **Empresas** (v2) para a nossa rede e token: hoje 502 em `company/list` e `job-title/list`,
   404 em `user/list`.
2. Existe ou está previsto um endpoint para **inativar a pessoa** (equivalente ao botão "Inativar Pessoa")?
3. Inativar **todos os vínculos** deixa a pessoa inativa e sem acesso?
4. O `id` de colaborador de Empresas é o mesmo `id` de usuário usado em Chamados (`requesterUserId`/`assigneeUserId`)?
5. Há previsão de **CPF** (campo ou filtro) na listagem de colaboradores da v2?

## 5.1 API v1 com token v1 (teste de 28/11/2026, 16h35)

Documento novo: *Listar unidades na API v1 do SULTS* (`GET https://api.sults.com.br/v1/empresas`, paginação
`start`/`limit` ≤ 100, filtro `ativo`, resposta em array, token puro no `Authorization`).

| Teste (só leitura) | Resultado |
|---|---|
| `GET /v1/empresas` | **200**: 1.012 unidades ativas em 11 páginas, 1.010 com CNPJ |
| `id` da v1 × coluna *Unidade ID* da Base SULTS | **996 de 996 iguais**; a API traz 14 lojas a mais que a exportação |
| `GET /v1/pessoas` | **200** (o token v1 também acessa pessoas, a única listagem com CPF) |

Consequência: o código da loja (`companyId`) pode vir direto da API v1, sempre atualizado, sem depender da
exportação manual da Base SULTS. O token v1 deve ficar só no `.env` (`SULTS_API_TOKEN_V1`).

## 6. Documentos que faltam nesta pasta

Adicionados em 28/11/2026 (tarde): *Listar cargos das unidades* e *Editar vínculo do colaborador*. Conferidos com o
código: `listar_cargos` em `robo/sults_api.py` já segue o documento. Novo teste às 16h: `job-title/list` ainda
responde **502** (módulo Empresas não liberado).

Foram lidos no site oficial e resumidos acima; vale salvá-los aqui para a equipe:

- Criar / Ativar / **Inativar vínculo do colaborador** (`/empresa/user/affiliation/…`)
- Empresa principal: colaboradores, cargos e vínculos (`/empresa-adm/…`)
- Enviar arquivo e Listar arquivos (`/attachment/…`)
- Limites de requisição (`/geral/limites`)
