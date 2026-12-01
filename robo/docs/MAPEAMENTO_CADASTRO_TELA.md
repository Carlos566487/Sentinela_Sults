# Mapeamento do cadastro pela tela da SULTS

O cadastro pela tela (`cadastro_tela.py`) faz no Edge o que a equipe faz à mão. Hoje ele abre o navegador, entra na
SULTS e para no primeiro passo ainda não mapeado, avisando o painel com "nao_mapeado". Nada é criado pela metade.

Para completar, cada passo precisa dos cliques reais da SULTS. A forma mais rápida é **gravar** um cadastro.

## 1. Gravar (recomendado)

1. Tenha uma pessoa de **teste**, com dados fictícios: nome, um CPF de teste válido, celular, uma loja e um cargo
   reais e um login que ainda não exista. Se a SULTS permitir, use uma unidade de teste.
2. Dê dois cliques em `robo\ferramentas\gravar_tela_cadastro.bat` e informe um nome, por exemplo `cadastro_pessoa`.
3. Abrem duas janelas: o **Edge**, já logado na SULTS, e o **Playwright Inspector**, que mostra o código gerado.
4. No Edge, faça o cadastro completo, devagar, **como faria à mão**:
   - chegar à tela de pessoas (menu, Aplicativos etc.);
   - **procurar o CPF** antes de criar (é como o robô evita duplicar);
   - criar a pessoa: nome, CPF, celular, e-mail;
   - vincular a unidade (loja) e o cargo;
   - criar o login, a senha provisória e a visão de acesso;
   - salvar e esperar a mensagem de sucesso.
5. Feche o Edge. O arquivo fica em `robo\mapeamento\cadastro_pessoa_<data>.py`. Essa pasta fica fora do git porque
   o arquivo tem o que foi digitado.
6. Envie o arquivo (ou cole o conteúdo) e anote o que a gravação não mostra (item 3).

Se o cadastro tiver telas diferentes conforme o caso (pessoa nova ou que já existe, mais de uma loja), grave uma vez
para cada caso, com nomes diferentes.

## 2. Se preferir descrever, sem gravar

Para cada tela, informe:

| Tela | O que informar |
|---|---|
| Caminho | Por onde se chega (menu > submenu > botão) e o endereço (URL) da barra do navegador |
| Busca por CPF | Onde digitar o CPF, como aparece "não encontrado" e como aparece uma pessoa existente (onde fica o login) |
| Formulário da pessoa | Nome exato de cada campo, quais são obrigatórios e se há abas |
| Unidade e cargo | Se a loja é escolhida por nome, CNPJ ou código; se o cargo é uma lista; onde fica a qualificação |
| Login e acesso | Onde se cria o login e a senha; nome da "visão"; se há confirmação de senha |
| Salvar | Texto do botão e mensagem de sucesso (print) |
| Erros comuns | Mensagens que a SULTS mostra (CPF já existe, login em uso, campo obrigatório) |

Prints de cada tela ajudam muito. Cubra o CPF real se usar uma pessoa real.

## 3. O que a gravação não mostra (anote à parte)

- Mensagens de erro e de sucesso (texto exato).
- Esperas: o que demora para carregar (listas de lojas e cargos).
- Campos que só aparecem depois de escolher outro (ex.: visão depende do cargo).
- Se o login e a senha são criados na mesma tela da pessoa ou depois.

## 4. Passos do robô (mapeados em 29/11/2026)

Fonte: gravação `robo/mapeamento/cadastro_20261129_122430.py` e os 19 prints de `docs/telas/Cadastro_Colaboradores`.
Os ids `j_idt…` da gravação mudam a cada versão da SULTS; o robô usa rótulos, textos e ids nomeados.

| Passo (`cadastro_tela.py`) | Tela da SULTS (print) | Como o robô encontra | No Teste |
|---|---|---|---|
| `abrir_cadastro` | 1–4: Aplicativos > Unidades > Colaboradores > + Nova Pessoa | endereço direto `/pessoa/i/novo/2`; se não abrir, pelo menu | roda |
| `buscar_cpf` | 5–7: CPF + Verificar CPF | campo "CPF*", digitado com máscara; pessoa existente = botão "Editar pessoa já existente" (lê nome e código, **não altera**) | roda |
| `preencher_pessoa` | 8–10: Nome, Email, Celular | "Nome*", `pessoa-form:multiplus-pessoa-email…`, `…-celular…` (confere o valor) | roda |
| `vincular_unidade` | 11–13: Empresa, Qualificação, Cargo | "Selecione uma empresa." (ou a lupa do campo) > caixa "Pesquisar…" (`empresa-global-filter-input`) > CNPJ > lupa ao lado da caixa (nunca o 1º botão do diálogo: é o X de fechar) > espera a lista inicial trocar > clique na opção da loja com o CNPJ (prints 11_A–11_E); listas `…qualificacao-selectOneMenu` e `…empresa-cargo-selectOneMenu` | roda |
| `criar_login` | 14–18: Visão, Usuário do Login, Senha, Confirme | "Selecionar" > janela (iframe) com a visão, com paginação; "Nome do usuário", "Nova Senha...", "Confirmar nova senha..." | roda |
| `salvar` | 19: Salvar | botão "Salvar" | **não roda** |
| `confirmar` | (após salvar) | a SULTS abre `/pessoa/i/editar/rapido/2/<id>/1`; o `<id>` é o código da pessoa. Senão, lê a mensagem da tela | **não roda** |

Cargo: o cargo da planilha é casado com a lista da SULTS sem acento e sem "(a)" ("Vendedora" = "Vendedor (a)";
"Gerente / Gerente de Loja" = "Gerente"). Sem um único cargo parecido, a linha volta "invalido" com os parecidos.
Visão vazia = `CADASTRO_VISAO_PADRAO` (padrão "Colaborador - Universidade Diniz"); qualificação vazia = Funcionário.

Testar o login no navegador sem cadastrar ninguém:
`..\.venv\Scripts\python cadastro_tela.py verificar-login` (na pasta `robo`).
