# Runbook de Deploy/Destroy no AWS Learn Lab

Procedimento operacional completo para provisionar o Moodle na AWS (região `us-east-1`) via Terraform, validar o deploy com o health check e destruir os recursos ao final da sessão.

Todos os comandos Terraform usam `-chdir=terraform` a partir da raiz do repositório, e assumem que os pré-requisitos (`terraform/terraform.tfvars.example` como modelo de variáveis, o root module em `terraform/` e o script `scripts/health-check.sh`) já estão no lugar.

> ⚠️ **Segredo em arquivo versionado?** Se qualquer segredo (chave `ASIA...`, senha, `db_password`) cair em commit: finalize o Lab imediatamente (End Lab), reporte ao professor e limpe o histórico do Git antes de qualquer novo commit (ver seção 7).

---

## 1. Credenciais do Learn Lab

As credenciais do AWS Academy Learner Lab são **temporárias** (validade de aproximadamente 4 horas), têm prefixo `ASIA` (STS) e **exigem session token** — pares access key/secret sozinhos não funcionam.

1. No console do curso, clique em **Start Lab** e aguarde o indicador verde.
2. Clique em **AWS Details → Show** e copie os três valores: `AWS_ACCESS_KEY_ID` (começa com `ASIA...`), `AWS_SECRET_ACCESS_KEY` e `AWS_SESSION_TOKEN`.
3. Exporte as variáveis no shell (opção A):

```bash
export AWS_ACCESS_KEY_ID="ASIA..."
export AWS_SECRET_ACCESS_KEY="..."
export AWS_SESSION_TOKEN="..."
export AWS_DEFAULT_REGION="us-east-1"
```

Ou configure o perfil via CLI (opção B) — o session token é obrigatório:

```bash
aws configure
# AWS Access Key ID: ASIA...
# AWS Secret Access Key: ...
# Default region name: us-east-1
# Default output format: json
aws configure set aws_session_token "..."   # o token NÃO é perguntado pelo wizard
```

4. Verifique a autenticação:

```bash
aws sts get-caller-identity
```

## 2. Validade das credenciais e rotação

As credenciais duram ~4h. **Regra prática:** para qualquer operação longa, rotacione as credenciais **antes de 3 horas de uso** — um `terraform apply` completo (RDS incluso) pode levar mais de 15 minutos, e o `terraform destroy` também.

- Para rotacionar: **End Lab → Start Lab**, copie as novas credenciais e reexporte as quatro variáveis de ambiente (ou refaça o `aws configure` com o novo session token). O estado local do Terraform, gravado no diretório de trabalho e ignorado pelo Git, preserva os recursos já aplicados.

**Se o `terraform apply` falhar com `ExpiredTokenException`** (ou `The security token included in the request is expired`):

1. Confirme que nenhuma alteração parcial corrompeu o estado: `terraform -chdir=terraform plan` (deve mostrar apenas o delta pendente).
2. Rotacione as credenciais conforme acima.
3. Retome com `terraform -chdir=terraform apply` — o estado local (ignorado pelo Git) identifica os recursos já criados e aplica apenas o que falta.

## 3. Deploy — init, plan, apply

Na raiz do repositório:

```bash
# 1. Inicializa o diretório de trabalho (providers, módulos locais)
terraform -chdir=terraform init

# 2. Gera e revisa o plano
terraform -chdir=terraform plan
```

Antes de confirmar, revise o plano. Ele deve conter **apenas recursos dos três módulos** (`terraform/modules/networking`, `terraform/modules/database`, `terraform/modules/compute`): VPC, subnets, IGW, route tables, Security Groups, db subnet group, RDS, EC2, key pair. **Nenhum recurso de IAM (usuários/roles/instance profiles), Route 53, ACM ou CloudFront deve aparecer** — o Learn Lab não permite e a infraestrutura não os usa (o instance profile `LabInstanceProfile`, que carrega a role `LabRole`, é consumido via data source, nunca criado).

Variáveis obrigatórias: preencha um `terraform/terraform.tfvars` local (copie de `terraform/terraform.tfvars.example`, que documenta cada campo) ou exporte `TF_VAR_db_password`, `TF_VAR_db_username`, `TF_VAR_ec2_public_key`, etc. O Git ignora `*.tfvars` (exceto o example) — nunca versione valores reais.

### Testar um branch antes do merge (`repo_branch`)

A EC2 **clona o repositório do GitHub** no boot — ela não usa os arquivos da sua máquina. Por padrão clona a `main` (`repo_branch = "main"`). Para validar na AWS um branch que ainda não foi integrado:

1. Faça **push** do branch para o seu fork (sem push, a EC2 não enxerga as alterações).
2. Aponte o clone para ele, no `terraform/terraform.tfvars` (`repo_branch = "fix/meu-branch"`) ou na linha de comando:

```bash
terraform -chdir=terraform apply -var 'repo_branch=fix/meu-branch'
```

3. Depois do merge na `main`, volte `repo_branch` para `"main"`. Como `user_data_replace_on_change = true`, trocar o branch num apply posterior **recria a EC2** (o RDS não é afetado).

```bash
# 3. Aplica (provisiona VPC + RDS + EC2 em um único apply)
terraform -chdir=terraform apply
```

## 4. Pós-apply — DNS público e bootstrap da instância

```bash
terraform -chdir=terraform output ec2_public_dns
```

A saída tem o formato `ec2-XX-XX-XX-XX.us-east-1.compute.amazonaws.com` — este é o endereço do Moodle (porta 80, sem Route 53/ACM/CloudFront).

O bootstrap da EC2 é feito pelo user_data (`terraform/modules/compute/user_data.sh`), que:

1. instala o Docker do Amazon Linux 2023, o **Docker Compose v2 em versão fixa** e o **plugin buildx em versão fixa >= 0.17** (o `docker compose build` exige buildx 0.17+, e o pacote da distribuição traz 0.12);
2. clona o fork no branch `repo_branch` (`git clone --depth 1 -b`);
3. obtém o DNS público da instância pelo **IMDSv2** e grava `MOODLE_WWWROOT=http://<dns-público>` no `.env` de produção, junto com o endpoint e as credenciais do RDS;
4. sobe o Moodle na porta 80; na primeira execução, o entrypoint do contêiner (`docker/moodle-entrypoint.sh`) gera o `config.php` e **instala o banco automaticamente** — não há instalador web;
5. espera até **20 minutos** pela página de login real; se ela não aparecer, encerra com `exit 1`.

O processo completo leva de 5 a 10 minutos (build da imagem + instalação do banco no RDS).

### Acompanhar e depurar o bootstrap (cloud-init)

O user_data roda pelo **cloud-init**. Como o script termina com `exit 1` quando o Moodle não sobe, o estado do cloud-init diz se o bootstrap deu certo:

```bash
ssh -i <sua-chave> ec2-user@$(terraform -chdir=terraform output -raw ec2_public_dns)

cloud-init status --long        # running → ainda instalando; done → sucesso; error → falhou
sudo tail -50 /var/log/cloud-init-output.log   # saída completa do user_data (set -x)
sudo docker ps                  # contêiner moodle em execução na porta 80?
sudo docker logs moodle-moodle-1 --tail=50     # logs do entrypoint (instalação do banco)
```

| Estado | Significado | O que fazer |
|---|---|---|
| `status: running` | O bootstrap ainda está em andamento | Aguarde; acompanhe com `tail -f /var/log/cloud-init-output.log` |
| `status: done` | Bootstrap concluído e login respondendo | Siga para o health check (seção 5) |
| `status: error` | Alguma etapa falhou (download, clone, build ou timeout de 20 min) | Leia o fim de `/var/log/cloud-init-output.log`: o script imprime `docker compose ps` e as últimas linhas de log antes do `exit 1` |

**Sem SSH** (porta 22 fechada ou IP mudou): no console EC2, selecione a instância → **Actions → Monitor and troubleshoot → Get system log**. O log do console inclui a saída do cloud-init (as mesmas linhas do `/var/log/cloud-init-output.log`).

Erros comuns no log:

- `compose build requires buildx 0.17.0 or later` → o buildx fixo não foi instalado (confira a etapa do buildx no início do log).
- `fatal: Remote branch ... not found` → `repo_branch` aponta para um branch que não existe no fork (faltou o push?).
- `ERRO de conexao` no log do contêiner → endpoint/credenciais do RDS; confira o `.env` gerado em `/opt/moodle/docker/.env` (só root lê).

## 5. Validação — health check

Com o DNS público da seção 4:

```bash
./scripts/health-check.sh http://ec2-XX-XX-XX-XX.us-east-1.compute.amazonaws.com
```

O script verifica: HTTP 200 na raiz; que a raiz **não** cai no instalador (`install.php`); HTTP 200 em `/login/index.php` **com o formulário de login real** (`name="username"` no corpo); e a string "Moodle" no corpo. São até 3 tentativas com intervalo de 30s, e ele encerra com exit 0 **somente** com o Moodle instalado — um Moodle parado no instalador web retorna exit 1. Também é possível abrir `http://ec2-XX-XX-XX-XX.us-east-1.compute.amazonaws.com` no navegador e conferir o Moodle (porta 80).

Se falhar, consulte `docs/troubleshooting.md`.

## 6. Verificação de isolamento do RDS

Confirme que o banco responde **apenas a partir da instância EC2** (porta 5432, `publicly_accessible = false`):

1. **Inspecione a regra do Security Group**: console VPC → Security Groups → grupo do RDS → inbound rules. A única regra de entrada deve ser TCP 5432 com origem = ID do Security Group da EC2 (nunca `0.0.0.0/0`).
2. **Teste a partir da instância** (SSH via chave da `ec2_public_key`, liberada apenas para `ssh_allowed_cidr`):

```bash
ssh -i <sua-chave> ec2-user@$(terraform -chdir=terraform output -raw ec2_public_dns)
# O Amazon Linux 2023 não traz o psql; um teste de porta TCP basta:
timeout 5 bash -c '</dev/tcp/<rds_address>/5432' && echo "RDS acessível a partir da EC2"
```

3. **Teste negativo**: da sua máquina (fora do SG da EC2), a conexão na porta 5432 do endpoint RDS deve falhar/timeout — isso confirma o isolamento.

O endpoint RDS está disponível em `terraform -chdir=terraform output rds_endpoint`.

## 7. Destroy e exposição acidental de segredos

Ao final da validação (ou antes de encerrar a sessão do Lab), libere os recursos e o crédito:

```bash
terraform -chdir=terraform destroy
```

Se um segredo for acidentalmente exposto (commit com credenciais, senhas ou chaves):

1. **Revogue imediatamente**: clique em **End Lab** no Learn Lab — isso invalida as credenciais temporárias. Se a exposição envolver a senha do banco, o runbook de apply seguinte deve usar um novo valor.
2. **Reporte ao professor** o incidente e o escopo do que foi exposto.
3. **Limpe o histórico do Git**: remova o commit com o segredo (ex.: `git rebase -i` ou recriação do branch a partir de um commit anterior, seguido de `git push --force` no fork) e verifique com `git log -p | grep -i ASIA` que nenhuma cópia permanece. Credenciais rotacionadas/revogadas não voltam a ser válidas.

---

**Referências no repositório**: modelo de variáveis em `terraform/terraform.tfvars.example`, módulos em `terraform/modules/`, bootstrap da instância em `terraform/modules/compute/user_data.sh`, validação HTTP em `scripts/health-check.sh`, ambiente Docker local em `docker/`, guias de apoio em `docs/` (setup do Lab em `docs/aws-learn-lab-setup.md`, troubleshooting em `docs/troubleshooting.md`), validação de configuração local em `docker/docker-compose.yml` e `docker/Dockerfile`.
