Você vai evoluir um robô RPA em Python que já está funcionando. Leia tudo antes de começar e não quebre o que existe.

## Contexto

Projeto: `C:\Agentes\Sentinela_Sultsobo` (antes: pasta própria do robô)
- `agente_inativacao_sults.py`: robô Playwright (Microsoft Edge) que trata chamados "Solicitação:Solicitação de inativação de Usuário" no sistema SULTS (https://oticasdiniz.sults.com.br). Ele é executado pelo `executar_agente.bat`.
- `README.md`: documentação completa, com os passos 1º a 30º.
- `docs/API_SULTS.md`: referência da API do SULTS (leia antes de codificar).
- `.env` / `.env.example`: configuração (credenciais só no `.env`, nunca no código).
- `historico/rastreabilidade.csv`: uma linha por tratamento (passo 14).

Fluxo atual, todo pelo navegador: login → Chamados → Fila/Recebido (passos 8 a 12, com "Assumir") → captar o CPF do chamado (13º) → rastreabilidade (14º) → nova guia → Unidades → Colaboradores → Nova Pessoa → Verificar CPF → Editar pessoa já existente → Inativar Pessoa → Sim → conferir o botão verde "Ativar Pessoa" (29º) → fim (30º).

Limitação atual: depois do 30º, o chamado continua aberto na SULTS.

## Objetivo

Criar um modo híbrido:
1. **Usar a API v2 do SULTS para ENCONTRAR os chamados** de inativação, no lugar da navegação pelos contadores Fila/Recebido.
2. **Manter no navegador** o "Assumir" e toda a inativação da pessoa (passos 15º a 29º), porque a API não tem endpoint para essas ações.
3. **Ao final, pela API, registrar a inativação no chamado e fechá-lo.**

## API (detalhes em docs/API_SULTS.md)

- Base: `https://api.sults.com.br`
- Cabeçalho `Authorization: <token v2>`, **sem** `Bearer`. Nas requisições com corpo, `Content-Type: application/json;charset=UTF-8`.
- Limite: **2 requisições/s por IP**. Faça uma pausa mínima de 0,5 s entre chamadas. No 429 (corpo em HTML, sem `Retry-After`), espere 1 s, 2 s, 4 s e 8 s antes de repetir. Repita também no 5XX. **Nunca** repita no 400, 401 ou 404.
- Erros: decida pelo status HTTP, não pelo texto de `{"error": "..."}`.
- Datas em UTC ISO 8601. Paginação v2: `page` começando em 0, até a resposta vir vazia.

Endpoints:
- `GET /api/v2/chamados/ticket/list`, com filtros `categoryId`, `status` (ex.: `NEW,IN_PROGRESS,AWAITING_ASSIGNEE`), `assigneeUserId`, `id` e `page`. Retorna um array com `id`, `subject`, `category{id,name}`, `assigneeUser{id,name}` (vazio = chamado na Fila), `requesterUser`, `company`, `status` e `openedAt`.
- `GET /api/v2/chamados/ticket/timeline-event/list?ticketId=N`. Retorna os eventos `{createdAt, user, type, comment{id, messageHtml, private}, status}`.
- `POST /api/v2/chamados/ticket/comment/add`, com corpo `{ticketId, actionUserId, messageHtml, private, status?}`. Valores de `status` aceitos: `NEW`, `IN_PROGRESS`, `AWAITING_REQUESTER`, `AWAITING_ASSIGNEE` e `RESOLVED` (**`CLOSED` não é aceito**). Resposta: `{"id": N}`.
- `PUT /api/v2/chamados/ticket/conclude`, com corpo `{ticketId, actionUserId}`. Resposta 200 sem corpo.

## O que implementar

### 1. Módulo novo `sults_api.py`
- Classe `SultsAPI` usando `requests`; adicione `requests` ao `requirements.txt`.
- Métodos: `listar_chamados(**filtros)` (já paginando), `timeline(ticket_id)`, `adicionar_interacao(ticket_id, html, privada, status=None)` e `concluir(ticket_id)`.
- Controle de ritmo (0,5 s), retentativa com espera crescente no 429/5XX, timeout de 30 s por requisição.
- Exceções próprias: `ApiTokenInvalido` (401), `ApiErroValidacao` (400), `ApiIndisponivel` (429/5XX esgotados).
- **Nunca** escreva o token em log, print ou exceção.

### 2. Novas variáveis no `.env` / `.env.example`
```
# API v2 do SULTS (token gerado em Segurança > API > Gestão de Tokens v2)
USAR_API=true
SULTS_API_URL=https://api.sults.com.br
SULTS_API_TOKEN=
# id do usuário do robô na SULTS (autor das interações)
SULTS_API_USUARIO_ID=
# id do assunto "Solicitação de inativação de Usuário"
SULTS_CATEGORIA_INATIVACAO_ID=
# resolver = interação + status RESOLVED | concluir = resolver + concluir | nao = não mexe no chamado
FECHAR_CHAMADO=resolver
```
Se `USAR_API=false`, ou se o token, o usuário ou a categoria estiverem vazios, o robô deve funcionar **exatamente como hoje** (modo 100% navegador). Registre no log qual modo está ativo.

### 3. Ferramenta `ferramentas/descobrir_ids.py`
Recebe um nº de chamado (ex.: `python ferramentas/descobrir_ids.py 2694`) e imprime `category.id`/`category.name` e `assigneeUser.id`/`assigneeUser.name`, para preencher `SULTS_CATEGORIA_INATIVACAO_ID` e `SULTS_API_USUARIO_ID`. Também imprime os eventos da timeline (tipo e os primeiros 300 caracteres de `messageHtml`, sem tags). Assim conferimos se o formulário com "CPF do colaborador" aparece na API.

### 4. Busca de chamados pela API (substitui os passos 8 a 11 quando `USAR_API=true`)
- Listar com `categoryId=SULTS_CATEGORIA_INATIVACAO_ID` e `status=NEW,IN_PROGRESS,AWAITING_ASSIGNEE`, ordenado por `openedAt` (o mais antigo primeiro).
- Preferência: primeiro os já assumidos pelo robô (`assigneeUser.id == SULTS_API_USUARIO_ID`), depois os sem responsável (Fila). Ignore os chamados de outro responsável e registre no log.
- Lista vazia → FIM ("nenhum chamado de inativação"), sem abrir o navegador.
- Não assuma chamados de outros assuntos: o passo 11.2 deixa de existir no modo API.

### 5. Assumir (12º), ainda no navegador
- Abrir direto `https://oticasdiniz.sults.com.br/chamados/interacoes/{id}`.
- Se houver o botão "Assumir" na tela do chamado, clicar. Se não houver e o chamado estiver sem responsável, ir para a Fila e clicar no "Assumir" da linha com `#{id}` (reaproveite `JS_PRIMEIRA_LINHA`/`clicar_assumir_marcado`, adaptando para achar a linha pelo número).
- Confirmar pela API que `assigneeUser.id` passou a ser o robô. Se não passou, faça uma parada de segurança.

### 6. CPF (13º)
- Tente primeiro pela timeline da API: procure "CPF do colaborador" no `messageHtml` (remova as tags e pegue a 1ª linha depois do rótulo).
- Se não achar, use a leitura atual da tela (`captar_dados_chamado`).
- Mantenha `normalizar_cpf`, `cpf_valido` e o CPF como **texto de 11 dígitos**. Registre no log de onde o CPF veio (`api` ou `tela`).

### 7. Passos 15º a 29º: **não alterar**.

### 8. Novos passos finais (só quando 29.1 = sucesso e `MODO_TESTE=false`)
- **30º - Registrar a inativação no chamado (API):** `comment/add` com `private=true` e o HTML:
  `<p>Usuário <b>{nome}</b> (CPF {cpf_mascarado}) inativado automaticamente em {dd/mm/aaaa hh:mm}.<br>Rastreio: {id_tratamento}</p>`
  - Se `FECHAR_CHAMADO` for `resolver` ou `concluir`, envie `status=RESOLVED`.
  - No log e na interação, o CPF aparece mascarado (`300.***.***-09`).
- **31º - Concluir o chamado (API):** só se `FECHAR_CHAMADO=concluir` (`PUT ticket/conclude`).
- **32º - Finalizar e parar o processo** (o antigo 30º).
- Se a API falhar nos passos 30º e 31º, **não desfaça a inativação**: grave o resultado `inativado_sem_fechar_chamado` na rastreabilidade, com o erro em `detalhe`, e termine com código de saída 5.
- Em `MODO_TESTE=true`: não escreva nada na SULTS pela API (só log: "MODO_TESTE: interação não enviada").

### 9. Rastreabilidade
- Adicione ao `historico/rastreabilidade.csv` as colunas `modo` (`api`/`navegador`), `origem_cpf` (`api`/`tela`), `interacao_id` e `chamado_fechado` (`resolvido`/`concluido`/`nao`).
- Ao ler um CSV antigo sem essas colunas, mantenha as linhas e preencha vazio.

## Regras que devem ser mantidas
- Tudo que já existe continua: `MODO_TESTE`, `CONFERIR_NOME`, `MAX_TENTATIVAS`, `MAX_VOLTAS`, as paradas de segurança, os prints, o log diário e os códigos de saída 0, 1, 2, 3 e 4 (o 5 é novo).
- Logs em português, no padrão atual: `NNº - descrição`.
- Credenciais e token só no `.env`. O `.env` e o `historico/` continuam no `.gitignore`.
- Código comentado em português, simples o bastante para um iniciante manter.

## Testes (obrigatórios antes de entregar)
1. Testes unitários em `tests/test_sults_api.py`, com `unittest.mock` (sem chamar a SULTS real), cobrindo: paginação até a lista vazia; 429 seguido de sucesso; 401 levantando `ApiTokenInvalido` sem retentativa; o token nunca aparecendo no log; a montagem dos filtros de listagem; e a extração do CPF de um `messageHtml` como `<p><b>CPF do colaborador</b><br>10020030088</p><p>1/1 Visto 07/10/2026</p>` (deve resultar em `10020030088`).
2. Teste de que, com `USAR_API=false`, o fluxo chama exatamente as mesmas funções de hoje.
3. Rode `python -m py_compile agente_inativacao_sults.py sults_api.py` e os testes com `python -m unittest`.

## Entregáveis
- `sults_api.py`, `ferramentas/descobrir_ids.py`, `tests/test_sults_api.py`, `agente_inativacao_sults.py` alterado, `requirements.txt` e `.env.example` atualizados.
- `README.md` atualizado: novo modo API, tabela de passos (1º a 32º), variáveis novas, como gerar o token, como usar o `descobrir_ids.py`, o código de saída 5 e a versão **3.0** no histórico.
- Ao terminar, mostre um resumo do que mudou e a sequência para o primeiro teste real:
  1. Preencher o token no `.env`.
  2. Rodar `descobrir_ids.py 2694`.
  3. Preencher os ids no `.env`.
  4. Rodar com `MODO_TESTE=true` e `FECHAR_CHAMADO=nao`.
  5. Depois, com `FECHAR_CHAMADO=resolver`.

Antes de editar, mostre o plano de mudanças e espere a minha confirmação.
