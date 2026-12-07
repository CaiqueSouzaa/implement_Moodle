# Correções Pendentes — Teste de Deploy de Ponta a Ponta

> Levantamento feito em 02/12/2026 a partir do branch `feature/terraform-aws`
> (commit `67013a5`). Nenhum código foi alterado durante o teste: apenas as
> variáveis de ambiente (`docker/.env` e `TF_VAR_*`).
>
> **Atualização em 07/12/2026:** as correções foram feitas no branch
> `fix/entrega-final-continuacao`; cada item resolvido cita o commit. O item 8
> foi resolvido com os secrets cadastrados no GitHub.
>
> **Checkpoint na AWS em 07/12/2026** (branch `fix/entrega-final-checkpoint`,
> `repo_branch` apontando para ele): `apply` com 16 recursos, Moodle instalado
> sozinho e login no DNS público cerca de 7 min depois da criação da EC2,
> `scripts/health-check.sh` com exit 0, RDS não público e aceitando a 5432 só do
> SG da EC2; `destroy` ao final. O teste revelou um defeito na espera do
> `user_data.sh` (item 7), corrigido em `853e1a0`.
>
> **Novo apply em 07/12/2026** (`main`, `repo_branch=main`): 16 recursos, EC2
> criada às 17:57 UTC, login no DNS público às 18:07 e `scripts/health-check.sh`
> com exit 0. O console da EC2 mostrou um segundo defeito na espera (item 7),
> corrigido em `45a5b76`; a EC2 foi recriada com a correção (o RDS ficou, e o
> Moodle subiu sobre o banco já instalado) e o `cloud-init` terminou sem erro às
> 18:17:44 UTC, com o login reconhecido na 2ª tentativa.

## Como foi testado

| Etapa | Resultado |
|---|---|
| `pytest tests/` | ✅ 123/123 passando |
| `terraform init` + `validate` | ✅ OK |
| `terraform fmt -check -recursive` | ❌ falha (item 4) |
| hadolint no `docker/Dockerfile` | ❌ exit 1 (item 5) |
| `docker compose up -d` local | ✅ sobe; Moodle fica no instalador web (item 3) |
| Instalação manual via CLI no Postgres local | ✅ instala (correção do `pgsql` deste branch funciona) |
| `terraform plan` + `apply` no Learn Lab | ✅ 16 recursos criados em ~6 min |
| Conectividade EC2 → RDS (`pg_isready`) | ✅ `accepting connections` |
| Bootstrap da EC2 (`user_data.sh`) | ❌ falha no build (item 1) |
| Instalação do Moodle no RDS | ❌ driver `pgsql` ausente (item 2) |
| `scripts/health-check.sh` | ⚠️ passa mesmo com o Moodle não instalado (item 6) |
| `terraform destroy` | ✅ 16/16 destruídos, conta verificada limpa |

---

## 🔴 Prioridade 1 — Bloqueiam o Moodle na AWS

### - [x] 1. `user_data.sh` não instala o buildx e o build da imagem aborta

- **Onde:** `terraform/modules/compute/user_data.sh:18`
- **Problema:** o script baixa o Docker Compose `latest` (v5.8.1 no teste), que
  exige o plugin **buildx ≥ 0.17**. O pacote `docker` do Amazon Linux 2023
  (25.0.14) não inclui buildx.
- **Evidência** (`/var/log/cloud-init-output.log` na EC2):
  ```
  + docker compose -f docker-compose.prod.yml -p moodle up -d --build
   Image moodle-moodle Building
  compose build requires buildx 0.17.0 or later
  cc_scripts_user.py[WARNING]: Failed to run module scripts-user
  ```
  Nenhum contêiner sobe e a porta 80 fica sem resposta.
- **Correção sugerida:** baixar também o plugin buildx para
  `/usr/local/lib/docker/cli-plugins/docker-buildx` e **fixar as versões** do
  Compose e do buildx (em vez de `latest`) para builds reproduzíveis.
- **Aceite:** `cloud-init status` retorna `done` e `docker ps` mostra o
  contêiner `moodle` rodando na porta 80.
- **Resolvido em:** `59f9a1b` — Compose v2.32.4 e buildx v0.17.0 fixos, buildx em `/usr/local/lib/docker/cli-plugins/`, URL conferida antes do download. Aceite na AWS em 07/12/2026 (checkpoint assistido, branch `fix/entrega-final-checkpoint`): a imagem foi construída e o contêiner subiu na porta 80. O `cloud-init` terminou em `error` por causa do item 7 (já corrigido em `853e1a0`). No novo apply do mesmo dia, com `853e1a0` e `45a5b76`, terminou sem erro.

### - [x] 2. A EC2 clona o `main`, que não tem a extensão `pgsql`

- **Onde:** `terraform/modules/compute/user_data.sh:26` (`git clone --depth 1 "${repo_url}"`)
- **Problema:** o clone pega o branch padrão (`main`, commit `191263e`), cujo
  `docker/Dockerfile` só instala `pdo_pgsql`. A correção que adiciona `pgsql`
  existe apenas em `feature/terraform-aws`. O Moodle usa o driver nativo `pgsql`.
- **Evidência** (diagnóstico na EC2 após instalar o buildx manualmente):
  ```
  $ php -m | grep pgsql
  pdo_pgsql
  $ php admin/cli/install.php --dbtype=pgsql ...
  Error, incorrect value "pgsql" for "dbtype"
  ```
- **Correção sugerida:** fazer o merge deste trabalho no `main` **e/ou**
  adicionar uma variável `repo_branch` e usar `git clone -b "${repo_branch}"`.
- **Aceite:** `php -m` dentro do contêiner da EC2 lista `pgsql`.
- **Resolvido em:** `59f9a1b` — variável `repo_branch` (default `main`) e `git clone --depth 1 -b "${repo_branch}"`. O merge na `main` continua pendente de autorização. Aceite na AWS em 07/12/2026 (checkpoint assistido, branch `fix/entrega-final-checkpoint`): a EC2 clonou o branch indicado e o Moodle instalou no RDS com o driver `pgsql`.

### - [x] 3. A instalação do Moodle não é automatizada (variáveis `MOODLE_*` são ignoradas)

- **Onde:** `docker/Dockerfile` (sem entrypoint), `docker/docker-compose.yml`,
  `terraform/modules/compute/user_data.sh` (passos 3 e 4)
- **Problema:** a imagem é `php:8.1-apache` pura + código do Moodle. Nada lê
  `MOODLE_DATABASE_HOST`, `MOODLE_DATABASE_PASSWORD`, `MOODLE_USERNAME`,
  `MOODLE_PASSWORD` etc. — elas só existem como variáveis de ambiente. Sem
  `config.php`, o Moodle fica no **instalador web** e alguém precisa digitar
  manualmente o endpoint e a senha do RDS. Vale para o local e para a AWS.
- **Evidência:** `ls /var/www/html/config.php` → `No such file or directory`
  após o `compose up`; a raiz responde `302 → /install.php`.
- **Correção sugerida:** criar um `docker-entrypoint` que, se
  `/var/www/html/config.php` não existir, rode
  `php admin/cli/install.php --non-interactive --agree-license` com as
  variáveis `MOODLE_*` (dbtype `pgsql`, host, nome, usuário, senha, wwwroot,
  admin) e depois inicie o Apache. Para a AWS, o `wwwroot` precisa ser o DNS
  público da EC2 (pode ser obtido via IMDSv2 no `user_data` e passado como
  variável, ex.: `MOODLE_WWWROOT`).
- **Aceite:** após `docker compose up -d` (local) e após o `terraform apply`
  (AWS), `/login/index.php` exibe o formulário de login sem passo manual.
- **Resolvido em:** `bedf14a` (entrypoint que gera o `config.php` e roda `install_database.php`) e `59f9a1b` (`MOODLE_WWWROOT` via IMDSv2). Aceite local verificado em 07/12/2026: login em 179 s após `docker compose up -d`, sem passo manual, e sem reinstalação após `restart` e `down`/`up`. Aceite na AWS em 07/12/2026 (checkpoint assistido, branch `fix/entrega-final-checkpoint`): `/login/index.php` exibiu o formulário no DNS público sem nenhum passo manual.

---

## 🟠 Prioridade 2 — CI e confiabilidade da validação

### - [x] 4. `terraform fmt -check -recursive` falha (quebra o `terraform-validate.yml`)

- **Onde:** `terraform/modules/compute/main.tf:62` (alinhamento do `user_data` e
  do mapa do `templatefile`)
- **Correção:** rodar `terraform fmt -recursive` em `terraform/`.
- **Observação:** o `terraform-plan.yml:48` usa `fmt -check` **sem**
  `-recursive`, então não pega problemas nos módulos — alinhar com o
  `terraform-validate.yml`.
- **Resolvido em:** `59f9a1b` (`terraform fmt` no módulo compute) e `62f87c9` (`terraform-plan.yml` com `fmt -check -recursive`).

### - [x] 5. hadolint retorna exit 1 (quebra o `docker-lint.yml`)

- **Onde:** `docker/Dockerfile`
  - `:17` — **DL3008** (warning): pinar versões no `apt-get install`
  - `:59` e `:146` — **DL3059** (info): `RUN` consecutivos
- **Correção:** pinar as versões dos pacotes apt **ou** criar um
  `.hadolint.yaml` com `ignored: [DL3008]` / `failure-threshold: warning`
  (justificando no comentário), e consolidar os `RUN` consecutivos.
- **Resolvido em:** `bedf14a` — pragma `# hadolint ignore=DL3008` justificado (o CI lê o Dockerfile por stdin e ignora `.hadolint.yaml`) e `RUN` consolidados; hadolint exit 0.

### - [x] 6. `health-check.sh` dá falso positivo com o Moodle não instalado

- **Onde:** `scripts/health-check.sh:52-77` e `docker/Dockerfile:105-111`
- **Problema:** com o Moodle no instalador (sem `config.php`), as 3 verificações
  passam e o script sai com `exit 0` — testado local e na EC2:
  - (a) a raiz redireciona para `install.php`, que responde 200 (`curl -L`);
  - (b) `/login/index.php` responde **200 com `Fatal error: Failed opening
    required '../config.php'`** no corpo, porque `display_errors` está ligado
    (a imagem não define `php.ini` de produção);
  - (c) a página do instalador contém a palavra "Moodle".
- **Correção sugerida:**
  - no Dockerfile, adicionar `display_errors=Off` (ou copiar
    `php.ini-production`), para erros fatais retornarem 500;
  - no script, falhar se a URL efetiva terminar em `install.php` e validar algo
    que só existe com o Moodle instalado (ex.: `name="username"` /
    `id="login"` no corpo de `/login/index.php`).
- **Aceite:** o script retorna `exit 1` com o Moodle no instalador e `exit 0`
  apenas após a instalação.
- **Resolvido em:** `37e88a0` (script rejeita `install.php` e exige `name="username"`) e `bedf14a` (`display_errors=Off`). Testado contra servidor HTTP local nos dois cenários.

### - [x] 7. Falha no bootstrap não é visível no `terraform apply`

- **Onde:** `terraform/modules/compute/user_data.sh:70-76`
- **Problema:** o `apply` termina com sucesso mesmo com o `user_data` quebrado
  (item 1). O laço de espera final também não sinaliza erro se o Moodle nunca
  responder.
- **Correção sugerida:** ao fim do laço, sair com erro se não houver resposta, e
  documentar no `docs/deploy-runbook.md` a checagem de `cloud-init status` /
  `/var/log/cloud-init-output.log` (via SSH ou "Get system log").
- **Resolvido em:** `59f9a1b` (espera de 20 min e `exit 1` no timeout) e `579bb1f` (runbook com `cloud-init status`, log e "Get system log").
- **Ajuste em:** `853e1a0` — no checkpoint AWS a espera consultava `http://localhost/login/index.php`, e o Moodle responde 303 para o `wwwroot` (DNS público) quando o Host é outro. O laço esgotou os 20 min e o `cloud-init` terminou em `error` às 12:46 UTC, com o Moodle no ar desde 12:29. A espera agora envia `Host` igual ao do `MOODLE_WWWROOT`; conferido contra a mesma instância (com o Host certo o formulário aparece, com `localhost` não). Falta repetir o `apply` para ver o `cloud-init` em `done`.
- **Segundo ajuste em:** `45a5b76` — no novo apply, com o Host certo, o console mostrou `curl: Failed writing body` a cada 10 s com o Moodle no ar: com `set -o pipefail`, `curl | grep -q` falha porque o `grep` sai no primeiro acerto e o `curl` recebe SIGPIPE (código 23). A espera agora salva a página em `/tmp/moodle-login.html` e roda o `grep` no arquivo; teste funcional com página maior que o buffer do pipe. Validado na AWS em 07/12/2026: EC2 recriada com a correção, login reconhecido na 2ª tentativa (329 s após o boot) e `Cloud-init ... finished` às 18:17:44 UTC, sem `Failed to run module`.

### - [x] 8. Secrets do `terraform-plan.yml`

- **Onde:** `.github/workflows/terraform-plan.yml`
- **Pendência:** o workflow exige 9 secrets (`AWS_ACCESS_KEY_ID`,
  `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` e 6 `TF_VAR_*`). Não foi possível
  verificar se estão configurados; os workflows foram reproduzidos apenas
  localmente. Lembrar de atualizar os secrets da AWS a cada sessão do Lab.
- **Resolvido em 07/12/2026:** os 9 secrets foram cadastrados no fork e o
  `terraform-plan.yml` rodou na `main` (commit `0db4e2e`) com sucesso em todos os
  passos: fmt, init, validate e plan
  ([execução #1](https://github.com/CaiqueSouzaa/implement_Moodle/actions/runs/47852139114)).
  Os secrets da AWS vencem com a sessão do Lab e precisam ser atualizados antes
  de cada nova execução.

---

## 🟡 Prioridade 3 — Ajustes e higiene

### - [x] 9. `docker-compose.yml` lê `.env.example` em vez de `.env`

- **Onde:** `docker/docker-compose.yml:24` e `:60` (`env_file: - .env.example`)
- **Problema:** se o aluno trocar as senhas no `.env` (como o README orienta),
  o Postgres continua recebendo `changeme_strong_password` do `.env.example`,
  enquanto o Moodle recebe a senha nova via `environment:`. Verificado com
  `docker compose --env-file <arquivo alterado> config`:
  ```
  POSTGRES_PASSWORD: changeme_strong_password      # serviço db
  MOODLE_DATABASE_PASSWORD: SenhaNovaDoAluno123    # serviço moodle
  ```
- **Correção:** trocar `env_file` para `.env` nos dois serviços (o teste
  `test_compose_no_hardcoded_creds.py` continua válido).
- **Resolvido em:** `bedf14a` — `env_file` com `path: .env` e `required: false` nos dois serviços.

### - [x] 10. Nomes dos volumes trocados e código do Moodle em volume nomeado

- **Onde:** `docker/docker-compose.yml:76-77` (e o compose gerado no
  `user_data.sh`)
- **Problema:** `moodle_data` monta em `/var/www/html` (código) e `moodle_www` em
  `/var/moodledata` (dados) — nomes invertidos. Além disso, com o código em
  volume nomeado, um rebuild da imagem (ex.: atualização do Moodle) **não**
  atualiza o código já copiado para o volume.
- **Correção sugerida:** persistir apenas `/var/moodledata` (e o `config.php`,
  se gerado em runtime) e renomear os volumes de forma coerente.
- **Resolvido em:** `bedf14a` (compose local) e `59f9a1b` (compose de produção): só `/var/moodledata` e `db_data` persistem; o código do Moodle fica na imagem.

### - [x] 11. Credenciais em texto puro no user data da EC2

- **Onde:** `terraform/modules/compute/main.tf` (`templatefile` com
  `db_password` e `moodle_password`)
- **Problema:** as senhas ficam legíveis no atributo user data da instância
  (`DescribeInstanceAttribute`) e no `terraform.tfstate`. Aceitável no Learn
  Lab, mas deve ser registrado em `docs/architecture-design.md` (seção
  Segurança) como limitação conhecida.
- **Resolvido em:** `579bb1f` — limitação registrada na seção Segurança do `docs/architecture-design.md`, com mitigações e a recomendação de Secrets Manager/SSM.

### - [x] 12. Artefatos de plano versionados

- **Onde:** `plan_full.txt` (raiz, 22 KB) e `terraform/plan_full.txt` (vazio)
- **Problema:** saída de `terraform plan` commitada. Verificado que não contém
  segredos (senha aparece como `(sensitive value)`), mas não deve ficar no repo.
- **Correção:** remover os dois arquivos e adicionar `plan_full.txt` /
  `*.plan.txt` ao `.gitignore`.
- **Resolvido em:** `3075ee2` — arquivos removidos; `.gitignore` cobre `plan_full.txt` e `*.plan.txt`.

### - [x] 13. Documentação cita o instance profile `LabRole`, que não existe

- **Onde:** `docs/aws-learn-lab-setup.md:267`, `docs/security-practices.md:395`,
  `docs/terraform-guide.md:372`, `docs/troubleshooting.md:313` (e trechos do
  `CHALLENGE.md` / `docs/architecture.md`)
- **Problema:** na conta do Learn Lab o instance profile se chama
  **`LabInstanceProfile`** (a role é `LabRole`). O código já usa o nome certo
  (`terraform/modules/compute/variables.tf`); os exemplos da documentação com
  `data "aws_iam_instance_profile" { name = "LabRole" }` falham com
  `NoSuchEntity`.
- **Correção:** atualizar os exemplos para `LabInstanceProfile`.
- **Resolvido em:** `579bb1f` — documentos atualizados para `LabInstanceProfile` (role `LabRole`).

---

## Ordem sugerida

1. Itens **1**, **2** e **3** (fazem o Moodle subir de fato na AWS).
2. Item **6** (para o health-check comprovar o resultado), depois **4** e **5**
   (CI verde).
3. Repetir o ciclo `apply` → `health-check` → `destroy` (ver
   `docs/deploy-runbook.md`).
4. Itens restantes de prioridade 2 e 3.
