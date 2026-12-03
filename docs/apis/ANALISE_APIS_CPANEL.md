# Análise das APIs do cPanel para o Sentinela_Sults

Análise dos 9 documentos `* cPanel.txt` desta pasta (UAPI do cPanel, versão 11.138), cruzada com o que o
Sentinela_Sults já faz. Data: 28/11/2026.

Uso pretendido: criar as caixas de e-mail
- dos **colaboradores** em `franquias.oticasdiniz.com.br` (ex.: `fulano.exemplo@franquias.oticasdiniz.com.br`);
- dos **diretores responsáveis** em `oticasdiniz.com.br`.

## 1. Resumo executivo

| Tema | Conclusão |
|---|---|
| **Criar e-mail** | `Email/add_pop` resolve: e-mail, senha, domínio e cota. É o núcleo da integração |
| **Trocar senha** | `Email/passwd_pop`: serve para "esqueci a senha do e-mail" e para gerar a senha provisória |
| **Excluir e-mail** | `Email/delete_pop`: **apaga a caixa e as mensagens** (exceto com `flags=passwd`). Não usar na inativação sem decisão formal; o certo é **suspender**, e a documentação de suspensão não está na pasta |
| **Importar CSV** | `CSVImport/doimport` exige um envio prévio pela API 2 (antiga), em duas etapas. Não compensa: criar uma a uma com `add_pop` dá resultado por pessoa |
| **Tokens** | `Tokens/create_full_access`, `list`, `rename`, `revoke`: o token tem **acesso total à conta cPanel** (arquivos, bancos, DNS, e-mails…). Exige cuidado redobrado (seção 4) |
| **account_name** | Só devolve o texto enviado. Não tem uso no projeto |
| **Hoje no sistema** | O painel só **monta** o endereço `login@franquias…`; a caixa é criada à mão no cPanel. O domínio dos diretores não existe no código |

## 2. Catálogo dos endpoints

Formato: `GET /<Módulo>/<função>`. Na UAPI o endereço completo costuma ser
`https://<servidor>:2083/execute/<Módulo>/<função>`. **Confirmar** o servidor e a porta com quem administra a hospedagem.

| Endpoint | Parâmetros | Resposta | Uso no Sentinela_Sults |
|---|---|---|---|
| `Email/add_pop` | `email` (usuário ou endereço), `password` **ou** `password_hash`, `domain`, `quota` (MB; `0`=ilimitado), `send_welcome_email` (0/1), `skip_update_db` | `result.data` = `usuario+dominio` | Criar a caixa do colaborador (Planilha 1 e 2) e do diretor |
| `Email/passwd_pop` | `email`, `password`, `domain` | `data` nulo | Redefinir a senha (pedidos "esqueci minha senha") |
| `Email/delete_pop` | `email`, `domain`, `flags` (`passwd` preserva a pasta), `skip_quota` | `data` nulo | **Evitar.** Só por decisão formal (LGPD e retenção) |
| `CSVImport/doimport` | `domain`, `id` (de `CSVImport::uploadimport`, API 2), `type` (`email`/`fwd`) | resultado por linha | Não recomendado (duas etapas, API antiga) |
| `Tokens/create_full_access` | `name` (letras, números, `-`, `_`), `expires_at` (epoch), `readonly` (0/1) | `data.token` (mostrado **uma única vez**) | Criar o token do robô (uma vez, pelo administrador) |
| `Tokens/list` | — | nome, criação, expiração, `has_full_access`, `readonly` | Conferir validade e expiração do token |
| `Tokens/rename` · `Tokens/revoke` | `name` (+ `new_name`) | `status` | Manutenção; `revoke` em caso de vazamento |
| `Email/account_name` | `account`, `display` | o próprio texto | Sem uso |

**Formato comum das respostas:** `{"apiversion":3, "func", "module", "result":{"status":1|0, "data", "errors",
"messages", "warnings", "metadata"}}`. O HTTP pode vir **200 mesmo com falha**: a decisão é pelo `result.status`, e o
motivo está em `result.errors` (ex.: "The account … already exists!").

## 3. Pontos de atenção técnicos

1. **Senha na URL.** A documentação descreve tudo como `GET` com `password` na *query string*, que fica em logs de
   servidor e de proxy. A UAPI também aceita `POST` (formulário). O robô deve usar **POST** para `add_pop` e
   `passwd_pop` e nunca registrar a URL com parâmetros.
2. **Autenticação.** Os documentos dizem *BasicAuth*. Com token, o cabeçalho da UAPI é
   `Authorization: cpanel <usuário_cpanel>:<TOKEN>` (validar no primeiro teste).
3. **Repetir a criação.** `add_pop` de uma caixa que já existe falha com "already exists". Para não duplicar nem
   confundir, conferir antes se a caixa existe (`Email/list_pops`, que **não está na pasta**) e tratar "já existe"
   como sucesso só se a caixa for a mesma pessoa.
4. **Recomendação do próprio cPanel.** `add_pop` é incompatível com o recurso *Reset Password*. O cPanel sugere
   `UserManager::create_user`. Se a recuperação de senha pelo próprio usuário for desejada, avaliar esse endpoint
   (documento não está na pasta).
5. **Dois domínios.** Confirmar se `oticasdiniz.com.br` e `franquias.oticasdiniz.com.br` estão **na mesma conta
   cPanel**. Se estiverem em contas diferentes, serão dois tokens.
6. **Cota.** Definir um padrão (ex.: 500 MB para colaborador; diretor maior?). `0`/ilimitado só vale para contas sem
   cota máxima.
7. **Login do e-mail = login da SULTS.** O painel já gera `nome.sobrenome` sem conflito na SULTS. Para o e-mail, o
   login precisa estar livre **também no cPanel**.

## 4. Segurança do token (crítico)

- `create_full_access` dá **acesso total à conta cPanel**: site, arquivos, bancos, DNS e todos os e-mails. Um
  vazamento compromete muito mais que o cadastro.
- Regras propostas, as mesmas do token da SULTS:
  - só no `.env` do robô (`CPANEL_URL`, `CPANEL_USUARIO`, `CPANEL_TOKEN`);
  - nunca em log, print, exceção ou saída `@@RESULTADO`;
  - o painel nunca vê o token.
- Criar com **`expires_at`** (ex.: 6 meses) e nome claro (`sentinela_sults_email`). Token expirado não é apagado:
  remover com `Tokens/revoke`.
- Se possível, a hospedagem deve criar uma **conta cPanel separada**, só com os domínios de e-mail, para limitar o
  alcance do token. Pela documentação, o token cPanel não se limita a uma função específica.
- `readonly=1` serve para um token de **consulta** (ex.: conferir se a caixa existe), mas não cria nem altera.

## 5. Como encaixaria no processo atual

| Momento | Hoje | Com a API do cPanel |
|---|---|---|
| Passo 3 · Concluir cadastro (Planilha 1 e 2) | Equipe cria a caixa à mão no cPanel | O robô cria `login@franquias.oticasdiniz.com.br` com senha provisória (`add_pop`, POST), antes de concluir o chamado |
| Interação ao diretor (Planilha 2) | Nome, login SULTS, senha provisória | + e-mail criado (a senha do e-mail pode ser a mesma senha provisória ou uma separada: **decisão necessária**) |
| Diretor responsável | Fora do sistema | Fluxo novo: caixa em `oticasdiniz.com.br`. Não há hoje fonte de dados nem tela para isso |
| Esqueci a senha (e-mail) | Manual | `passwd_pop` com senha provisória |
| Inativação | Robô inativa na SULTS | **Suspender** a caixa (endpoint não documentado aqui), nunca excluir sem decisão |

## 6. Decisões e respostas (28/11/2026)

| Tema | Resposta |
|---|---|
| Domínios | **Contas cPanel diferentes**: `franquias.oticasdiniz.com.br` (colaboradores) na conta `franquiasoticas`; `oticasdiniz.com.br` (diretores) na conta `oticasdinizcom`. Serão duas configurações no `.env` |
| Token | Fornecido para a conta dos colaboradores. A conta dos diretores ainda **não tem token** (só a senha do painel, que o robô não deve usar) |
| Senha | **A mesma senha provisória** na SULTS e no e-mail |
| Cota | Ilimitada (`quota=0`), como as caixas atuais |
| Inativação | Suspender login e recebimento (reversível), sem excluir a caixa |
| Documentos faltantes | `list_pops`, suspender/reativar e `UserManager::create_user`: a equipe vai providenciar |

As credenciais ficam **só** no `robo/.env` (fora do git), nunca neste documento.

### Verificação de rede (28/11/2026, sem credenciais)

| Item | Resultado |
|---|---|
| Endereço do cPanel | `https://cpanel.oticasdiniz.com.br:2083`: responde (tela do cPanel), certificado **válido até 06/02/2027**. As duas contas estão no mesmo servidor (200.219.222.104) |
| `franquias.oticasdiniz.com.br` | Sem endereço de site (por isso o aviso de SSL vencido no painel não atrapalha a API), mas o **MX aponta para `mx.oticasdiniz.com.br` = 200.219.222.104**, o próprio servidor cPanel. Caixas criadas no cPanel **recebem e-mail** ✅ |
| `oticasdiniz.com.br` | Site em outro servidor (18.215.89.131) e **MX no Google Workspace** (`aspmx.l.google.com`). Caixas criadas no cPanel dessa conta **não recebem e-mails de fora**: a entrega vai para o Google ⚠️ |

### Teste de leitura com o token (28/11/2026)

| Chamada (só leitura) | Resultado |
|---|---|
| `Tokens/list` (conta `franquiasoticas`) | ✅ Token **`Sentinela_Sults`**: acesso total, não somente leitura, **sem expiração** (recomendado definir) |
| `Email/list_pops` | ✅ **4.306 caixas** em `franquias.oticasdiniz.com.br` (+ a caixa padrão da conta). O endpoint funciona, mesmo sem documento na pasta |
| `Email/list_pops_with_disk` | ✅ Traz por caixa: login, domínio, uso/cota de disco e **situação de suspensão** (`suspended_incoming`, `suspended_login`) |

Autenticação confirmada: `Authorization: cpanel franquiasoticas:<TOKEN>` em `https://cpanel.oticasdiniz.com.br:2083/execute/<Módulo>/<função>`.

**Decisão (28/11/2026):** a criação dos e-mails dos **diretores fica como está (fora do sistema)**. A prioridade é
a criação dos e-mails dos **colaboradores**, onde a demanda é maior.

**Consequência para os diretores (se um dia entrarem):** se os e-mails `@oticasdiniz.com.br` em uso são contas do **Google Workspace**,
criá-los pelo cPanel não funciona. Seria preciso usar a API do Google (Admin SDK Directory), ou confirmar com a
hospedagem por que o cPanel dessa conta guarda caixas desse domínio.

## 7. Implementado (v3.6, 28/11/2026)

Criação do e-mail dos colaboradores no passo *Concluir cadastro* (ver `robo/README.md` §2.7). Testado contra o cPanel
real só com leitura: 4.306 caixas lidas; login livre → "seria criada"; login existente → bloqueado. A criação de
verdade depende de `CPANEL_FRANQUIAS_*` no `robo/.env` e dos chamados em Produção.

## 7.1 Implementado (v3.12, 01/12/2026): exclusão na inativação

**Decisão (01/12/2026):** na inativação, **excluir** a caixa do colaborador, **sem guardar as mensagens** (substitui a
decisão de 28/11 de apenas suspender). `Email/delete_pop` por POST, sem `flags`. O e-mail é lido na página da pessoa na
SULTS depois da garantia do 29.1 (a API da SULTS não serve: `/api/v2/empresa/user/list` responde 404 e `/v1/pessoas`
exige token v1). Validado no cPanel real com uma caixa descartável (criada, protegida pelo Teste e pelo CPF diferente,
excluída e conferida).

## 7.2 Implementado (v3.13, 03/12/2026): opção de inativar (suspender)

O painel passa a oferecer as duas ações, escolhidas a cada execução: **Inativar** (suspender) ou **Excluir**. A suspensão usa `Email/suspend_login`, `Email/suspend_incoming` e `Email/suspend_outgoing` (POST, parâmetro `email` com o endereço completo) e é conferida em `Email/list_pops_with_disk`, que traz `suspended_login` e `suspended_incoming` (não traz `suspended_outgoing`). Validado no cPanel real com uma caixa descartável: antes `suspended_login=None` e `suspended_incoming=0`; depois os dois `1`; a caixa continua existindo. A caixa foi excluída no fim do teste. Para reativar: `unsuspend_login`, `unsuspend_incoming` e `unsuspend_outgoing` (pelo cPanel; o robô não reativa).

## 8. O que falta (diretores e inativação)

1. Do administrador da hospedagem:
   - endereço do cPanel (servidor e porta);
   - usuário da conta;
   - confirmação de que os dois domínios estão na mesma conta;
   - criação do token com expiração.
2. Documentos que faltam nesta pasta:
   - `Email/list_pops` (conferir se a caixa existe);
   - `Email/suspend_login`, `unsuspend_login`, `suspend_incoming` (inativação);
   - `UserManager::create_user` (alternativa recomendada).
3. Decisões:
   - cota padrão;
   - mesma senha provisória para SULTS e e-mail ou senhas separadas;
   - política para caixas de inativados (suspender ou excluir, e após quanto tempo);
   - regra de login e fonte de dados dos diretores.
