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

Antes de confirmar, revise o plano. Ele deve conter **apenas recursos dos três módulos** (`terraform/modules/networking`, `terraform/modules/database`, `terraform/modules/compute`): VPC, subnets, IGW, route tables, Security Groups, db subnet group, RDS, EC2, key pair. **Nenhum recurso de IAM (usuários/roles/instance profiles), Route 53, ACM ou CloudFront deve aparecer** — o Learn Lab não permite e a infraestrutura não os usa (`LabRole` é consumido via data source, nunca criado).

Variáveis obrigatórias: preencha um `terraform/terraform.tfvars` local (copie de `terraform/terraform.tfvars.example`, que documenta cada campo) ou exporte `TF_VAR_db_password`, `TF_VAR_db_username`, `TF_VAR_ec2_public_key`, etc. O Git ignora `*.tfvars` (exceto o example) — nunca versione valores reais.

```bash
# 3. Aplica (provisiona VPC + RDS + EC2 em um único apply)
terraform -chdir=terraform apply
```

## 4. Pós-apply — DNS público e bootstrap da instância

```bash
terraform -chdir=terraform output ec2_public_dns
```

A saída tem o formato `ec2-XX-XX-XX-XX.us-east-1.compute.amazonaws.com` — este é o endereço do Moodle (porta 80, sem Route 53/ACM/CloudFront).

O bootstrap da EC2 é feito pelo user_data (`terraform/modules/compute/user_data.sh`): instala Docker 24+ e Docker Compose v2, clona seu repositório, gera o `.env` apontando para o RDS e sobe o serviço Moodle na porta 80. Isso leva alguns minutos (build da imagem no primeiro boot). Se o Moodle não responder, acompanhe o log: no console EC2, selecione a instância → **Actions → Instance settings → Edit user data / Get instance screenshot**, ou via **Instance → Monitor & Troubleshoot → Get system log**, e confira o progresso do user data.

## 5. Validação — health check

Com o DNS público da seção 4:

```bash
./scripts/health-check.sh http://ec2-XX-XX-XX-XX.us-east-1.compute.amazonaws.com
```

O script executa 3 verificações (HTTP 200 na raiz, HTTP 200 em `/login/index.php`, string "Moodle" no corpo), com até 3 tentativas e intervalo de 30s, e encerra com exit 0 no sucesso. Também é possível abrir `http://ec2-XX-XX-XX-XX.us-east-1.compute.amazonaws.com` no navegador e conferir o Moodle (porta 80).

Se falhar, consulte `docs/troubleshooting.md`.

## 6. Verificação de isolamento do RDS

Confirme que o banco responde **apenas a partir da instância EC2** (porta 5432, `publicly_accessible = false`):

1. **Inspecione a regra do Security Group**: console VPC → Security Groups → grupo do RDS → inbound rules. A única regra de entrada deve ser TCP 5432 com origem = ID do Security Group da EC2 (nunca `0.0.0.0/0`).
2. **Teste a partir da instância** (SSH via chave da `ec2_public_key`, liberada apenas para `ssh_allowed_cidr`):

```bash
ssh -i <sua-chave> ec2-user@$(terraform -chdir=terraform output -raw ec2_public_dns)
psql "host=<rds_endpoint> port=5432 dbname=meubanco user=meuusuario" -c '\conninfo'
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
