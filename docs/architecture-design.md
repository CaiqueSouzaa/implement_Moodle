# Design de Arquitetura

## Visão Geral

O objetivo desta infraestrutura é provisionar, de forma totalmente automatizada com Terraform, um ambiente Moodle 4.x na AWS, dentro das restrições de permissão do AWS Learn Lab. A solução publica o Moodle em uma instância EC2 `t3.medium` (Amazon Linux 2023) que executa Docker, e usa um banco de dados gerenciado RDS PostgreSQL 15 (`db.t3.micro`) hospedado em subnets privadas da VPC.

O bootstrap da instância é idempotente e determinístico: o `user_data.sh` (renderizado via `templatefile`) instala o Docker Engine e o plugin Compose v2 em **versões fixas** (`COMPOSE_VERSION=v2.32.4` e `BUILDX_VERSION=v0.17.0` — a exigência mínima do `docker compose build`), instala o buildx no caminho padrão `/usr/local/lib/docker/cli-plugins/docker-buildx` após validar a existência da release com `curl -fsI` na URL do asset `buildx-v0.17.0.linux-amd64` (com `exit 1` se a release não existir), clona o fork do aluno com `git clone --depth 1 -b "${repo_branch}" "${repo_url}" /opt/moodle` (a variável `repo_branch` tem default `main` e consta no `terraform.tfvars.example`, que expõe 8 chaves), obtém o DNS público da instância via **IMDSv2** (token PUT em `latest/api/token` com TTL de 300s + `meta-data/public-hostname`, com fallback para o `public-ipv4` quando o hostname vem vazio), grava `MOODLE_WWWROOT=http://<dns-público>` no `.env` de produção, escreve um Compose de produção sem serviço de banco (o banco é o RDS) e sobe o stack na porta 80.

A instalação do Moodle é automática: o entrypoint `moodle-entrypoint.sh` da imagem espera o PostgreSQL aceitar conexões (loop de até 120 x 5s via `pg_isready`/`nc`/PDO), gera o `config.php` a cada start (dbtype `pgsql`, prefix `mdl_`, dataroot `/var/moodledata`, `wwwroot` do `MOODLE_WWWROOT`), checa a tabela `mdl_config` via PDO e, se ausente, instala o banco com `php admin/cli/install_database.php --agree-license` como `www-data`, finalizando com `exec docker-php-entrypoint "$@"` (Apache em foreground). O código do Moodle vive **na imagem** (`/var/www/html` não é volume); apenas o dataroot `moodledata` persiste. Após o `docker compose up`, o user data mantém uma **espera ativa de 20 minutos** (120 iterações x 10s) pela página real de login (`/login/index.php` contendo `name="username"`); esgotado o prazo, o script emite diagnóstico (status e logs dos contêineres, caminho do `cloud-init-output.log`) e termina com `exit 1`, sinalizando falha no cloud-init em vez de deixar a instância "no ar" sem Moodle.

A conexão com o banco atravessa apenas a rede privada da VPC: a EC2 consulta o RDS na porta 5432 por meio do endpoint privado, e o Security Group do RDS só aceita tráfego originado no Security Group da EC2. O RDS não tem IP público (`publicly_accessible = false`) e não existe rota de internet para as subnets privadas. As decisões de alto nível que guiaram a implementação foram: código Terraform modular (`networking`, `database`, `compute`) com wire-up explícito no root; uso do instance profile **LabInstanceProfile** (que carrega a role `LabRole`) via data source, já que o Learn Lab proíbe a criação de IAM roles; credenciais fornecidas exclusivamente por variáveis sensíveis (`TF_VAR_*`), sem hardcode; e estado do Terraform mantido localmente (backend padrão), suficiente para o escopo do Lab.

## Diagrama de Arquitetura

```mermaid
graph TD
    INTERNET["🌐 Internet"]

    subgraph VPC["VPC — 10.0.0.0/16 (us-east-1)"]
        IGW["Internet Gateway"]
        RT["Route Table Pública\n0.0.0.0/0 → IGW"]

        subgraph PublicSubnet["Subnet Pública — 10.0.1.0/24 (us-east-1a)"]
            SG_EC2["Security Group EC2\nIngresso: TCP 80 (0.0.0.0/0)\nIngresso: TCP 22 (CIDR do aluno)\nEgresso: liberado"]
            EC2["EC2 t3.medium — Amazon Linux 2023\nIP público (IMDSv2 → MOODLE_WWWROOT)\nDocker + Compose v2.32.4 (fixo)\nbuildx v0.17.0 em /usr/local/lib/docker/cli-plugins\nuser_data clona o fork (repo_url + repo_branch)\nMoodle 4.x na porta 80"]
        end

        subgraph PrivA["Subnet Privada — 10.0.2.0/24 (us-east-1a)"]
            RDS["RDS PostgreSQL 15\ndb.t3.micro\n20 GB gp2\npublicly_accessible = false"]
        end

        subgraph PrivB["Subnet Privada — 10.0.3.0/24 (us-east-1b)"]
            SNB["Membro do DB Subnet Group\n(sem instância ativa)"]
        end

        SG_RDS["Security Group RDS\nIngresso: TCP 5432\norigem: SG da EC2"]
    end

    LABIP["LabInstanceProfile — IAM Instance Profile\n(role LabRole) via data source"]

    INTERNET -->|"HTTP :80"| IGW
    IGW --> RT
    RT --> EC2
    EC2 -->|"PostgreSQL :5432 (privado)"| RDS
    RDS -.-> SNB
    EC2 -.->|"instance profile"| LABIP
    SG_EC2 --- EC2
    SG_RDS --- RDS
```

O fluxo de acesso é: **Internet → IGW → Route Table pública → EC2 (Moodle/Docker) → RDS PostgreSQL** na rede privada. A subnet `10.0.3.0/24` (us-east-1b) existe apenas para satisfazer a exigência do `aws_db_subnet_group` de duas AZs distintas; o endpoint do RDS atende na subnet us-east-1a. O IP público da EC2, além de servir o HTTP, alimenta o `MOODLE_WWWROOT` via IMDSv2 no bootstrap.

## Decisões de Design

| Componente | Escolha | Justificativa |
|---|---|---|
| Tipo de instância EC2 | `t3.medium` | 2 vCPUs e 4 GB de RAM cobrem os requisitos oficiais do Moodle 4.x para carga educacional; a família `t3` está disponível no AWS Learn Lab e o custo é compatível com o crédito do Lab. |
| Engine do banco de dados | RDS PostgreSQL 15 | Compatível com o ambiente Docker local (`postgres:15`) usado no desenvolvimento, garantindo paridade entre local e cloud; suportado no AWS Learn Lab. |
| Classe da instância RDS | `db.t3.micro` | Menor classe disponível (2 vCPUs compartilhados, 1 GB RAM), suficiente para carga de estudo e minimizando o consumo do crédito do Lab. |
| Armazenamento RDS | 20 GB gp2 | Espaço suficiente para o Moodle, plugins e dados de curso do escopo do desafio; gp2 é o padrão suportado sem configuração extra. |
| AMI da EC2 | Amazon Linux 2023 | AMI mantida pela AWS, com Docker instalável via `dnf`, footprint enxuto e alinhada à documentação de user data do template. |
| Topologia de rede | 1 subnet pública + 2 privadas | EC2 pública para acesso HTTP/SSH; RDS isolado em subnet privada; a segunda AZ (us-east-1b) é obrigatória para o `aws_db_subnet_group` do RDS. |
| Acesso IAM na EC2 | Instance profile `LabInstanceProfile` (role `LabRole`) via data source | O AWS Learn Lab não permite criar IAM roles/policies/instance profiles; o `LabInstanceProfile` pré-existente, que carrega a role `LabRole`, é referenciado com `data "aws_iam_instance_profile"`. |
| Versões de Compose/buildx | Fixas: v2.32.4 / v0.17.0 | Versões flutuantes (`releases/latest`) quebram o bootstrap quando a upstream muda; a v0.17.0 do buildx é o mínimo exigido pelo `docker compose build`, instalado no caminho padrão `/usr/local/lib/docker/cli-plugins/docker-buildx` com verificação prévia da URL da release. |
| Branch do fork | Variável `repo_branch` (default `main`) | Permite testar branches de correção antes do merge (ex.: `repo_branch = "fix/entrega-final"`), sem editar o user data; clonagem rasa com `--depth 1 -b`. |
| `MOODLE_WWWROOT` | IMDSv2 (token PUT + public-hostname) | O wwwroot precisa refletir o DNS público real da instância; obtido em tempo de bootstrap via IMDSv2 (obrigatório na plataforma), com fallback para o IP público. |
| Instalação do Moodle | `moodle-entrypoint.sh` (install_database.php) | Elimina o instalador web manual: o entrypoint detecta `mdl_config` e instala o banco via CLI na primeira execução, como `www-data`, repassando ao `docker-php-entrypoint`. |
| Código do Moodle | Na imagem (não em volume) | `/var/www/html` é conteúdo da imagem Docker; apenas o dataroot `moodledata` (e `db_data` no ambiente local) persiste em volume, evitando código mutável e conflitos de permissão. |
| Sem HTTPS nativo | HTTP :80 no DNS público da EC2 | ACM e CloudFront são bloqueados no Learn Lab; o `CHALLENGE.md` reconhece essa limitação para o ambiente educacional. |
| Sem Auto Scaling | EC2 única | O LabRole do Lab não cria Launch Templates/ASGs de forma confiável e o escopo educacional não exige HA. |
| Backend do Terraform | Estado local (padrão) | Suficiente para o escopo do Lab; a migração para S3 + DynamoDB (remote state) é opcional e documentada no repositório. |

## Componentes

### VPC

VPC com CIDR `10.0.0.0/16` na região `us-east-1`, com `enable_dns_hostnames = true` (necessário para o endpoint do RDS resolver pelo nome). Criada pelo módulo `networking`.

### Subnets

- **Pública** — `10.0.1.0/24`, AZ `us-east-1a`, `map_public_ip_on_launch = true`; hospeda a instância EC2 (com IP público, que também alimenta o `MOODLE_WWWROOT`).
- **Privada A** — `10.0.2.0/24`, AZ `us-east-1a`; hospeda a instância RDS PostgreSQL.
- **Privada B** — `10.0.3.0/24`, AZ `us-east-1b`; integra o DB Subnet Group (exigência de 2 AZs), sem instância ativa.

### Internet Gateway e Route Table

Internet Gateway anexado à VPC e Route Table pública com a rota `0.0.0.0/0 → IGW`, associada apenas à subnet pública. As subnets privadas não possuem rota para a internet, o que impede qualquer saída direta do RDS para fora da VPC.

### Security Group — EC2

Ingresso: TCP 80 aberto a `0.0.0.0/0` (acesso HTTP ao Moodle) e TCP 22 restrito ao CIDR do aluno (`var.ssh_allowed_cidr`, variável obrigatória — nunca `0.0.0.0/0`). Egresso liberado para permitir o pull de imagens Docker, o clone do fork via HTTPS e a conexão ao RDS.

### Security Group — RDS

Ingresso: apenas TCP 5432 com origem no Security Group da EC2 (referência SG-a-SG). Nenhuma outra porta ou origem é aceita; o banco não é alcançável diretamente da internet.

### Instância EC2

`t3.medium`, AMI Amazon Linux 2023, subnet pública `10.0.1.0/24`, key pair criado a partir do conteúdo da variável `ec2_public_key` e instance profile **`LabInstanceProfile`** (role `LabRole`) via data source. O `user_data.sh` executa o bootstrap descrito a seguir:

1. **Ferramentas com versões fixas** — instala Docker via `dnf`, baixa o plugin Compose `docker-compose-linux-x86_64` da release `v2.32.4` e o buildx `v0.17.0`: antes de baixar, valida a URL da release com `curl -fsI`; instala o binário em `/usr/local/lib/docker/cli-plugins/docker-buildx` com `chmod +x` (falha com `exit 1` se a release não existir); habilita o serviço Docker e adiciona `ec2-user` ao grupo `docker`.
2. **Clone do fork** — `git clone --depth 1 -b "${repo_branch}" "${repo_url}" /opt/moodle`, com `repo_branch` parametrizada (default `main`; 8 chaves no `terraform.tfvars.example`).
3. **`MOODLE_WWWROOT` via IMDSv2** — token obtido com `curl -fsS -X PUT` em `http://169.254.169.254/latest/api/token` (TTL 300s) e hostname lido de `meta-data/public-hostname`; se vazio, faz fallback para `meta-data/public-ipv4` (e `exit 1` se ambos falharem). O valor `http://<dns>` é gravado no `.env` de produção (modo 0600).
4. **`.env` de produção** — credenciais do RDS (`MOODLE_DATABASE_HOST/PORT_NUMBER/NAME/USER/PASSWORD`, renderizadas pelo Terraform) e administrador Moodle (`MOODLE_USERNAME`, `MOODLE_PASSWORD`, `MOODLE_SITE_NAME`).
5. **Compose de produção** — apenas o serviço `moodle` (build local, porta 80), `env_file` no formato lista com `required: false`, `MOODLE_WWWROOT` interpolado do `.env` e volume único `moodledata:/var/moodledata` (o código fica na imagem; sem serviço de banco — o RDS assume esse papel).
6. **Sobe o stack e espera ativamente** — `docker compose -f docker-compose.prod.yml -p moodle up -d --build` e, em seguida, loop de até **20 minutos** (120 x 10s) testando `curl -fsS http://localhost/login/index.php | grep -q 'name="username"'`; ao esgotar, imprime diagnóstico (`docker compose ps`, `logs --tail=20`, caminho do `/var/log/cloud-init-output.log`) e encerra com **`exit 1`**, marcando o cloud-init como falho.

Dentro do contêiner, o entrypoint `moodle-entrypoint.sh` (copiado pelo Dockerfile com `--chmod=755` e definido como `ENTRYPOINT`) espera o PostgreSQL, gera o `/var/www/html/config.php` a cada start, checa `mdl_config` via PDO, instala o banco via `admin/cli/install_database.php --agree-license` na primeira execução e repassa ao `docker-php-entrypoint` (Apache). O Dockerfile fixa `display_errors=Off` e `log_errors=On` no PHP.

### RDS PostgreSQL

Instância `db.t3.micro`, engine PostgreSQL 15, armazenamento de 20 GB gp2, `publicly_accessible = false`, `multi_az = false`, sem senha em hardcode (usuário e senha via `TF_VAR_db_username` / `TF_VAR_db_password`), alocada no DB Subnet Group formado pelas duas subnets privadas. O acesso ocorre exclusivamente pelo endpoint privado na porta 5432.

## Segurança

- **Isolamento de rede** — o RDS fica em subnet privada, sem IP público e sem rota de internet; a única via de acesso é o tráfego interno da VPC originado na EC2.
- **Princípio do menor privilégio nos Security Groups** — o SG do RDS abre apenas a porta 5432 e apenas para o SG da EC2; o SSH da EC2 é restrito ao CIDR do aluno (formato /32, ex.: `203.0.113.10/32`), nunca a `0.0.0.0/0`.
- **Gerenciamento de credenciais** — senhas e chaves (`db_password`, `moodle_password`, `ec2_public_key`, `db_username`) são variáveis Terraform marcadas `sensitive = true`, fornecidas via `TF_VAR_*`, sem valores padrão e sem hardcode em `.tf`, compose ou workflows. O `terraform.tfvars` real está no `.gitignore` e o repositório carrega apenas `terraform.tfvars.example`.
- **Limitação conhecida — segredos no user data e no tfstate** — por restrição do escopo do Lab, as credenciais do RDS e do admin Moodle são renderizadas no `user_data` da instância e, portanto, ficam visíveis para quem consegue ler o user data do EC2 (console/IAM) ou o arquivo `terraform.tfstate` (que armazena o user data em texto plano). Mitigações aplicadas: o SSH é restrito a um único CIDR `/32` do aluno, o `.env` na instância é criado com modo `0600` e o `terraform.tfstate` nunca é versionado. **Para produção, recomenda-se substituir as variáveis por um gerenciador de segredos (AWS Secrets Manager/SSM Parameter Store)**, com as credenciais buscadas em tempo de bootstrap, eliminando a exposição no user data e no state.
- **Acesso SSH restrito** — a variável obrigatória `ssh_allowed_cidr` força o aluno a informar o próprio IP (ex.: `203.0.113.10/32`) em vez de abrir a porta 22 ao mundo.
- **IMDSv2** — a coleta de metadados usa token de sessão (PUT com TTL), aderente à exigência da plataforma e à boa prática de proteger o endpoint contra SSRF.
- **IAM sem criação de recursos** — o instance profile `LabInstanceProfile` (role `LabRole`) é obtido por `data "aws_iam_instance_profile"`; nenhum `aws_iam_role`, `aws_iam_policy` ou instance profile é criado, respeitando as restrições do AWS Learn Lab.

## Escalabilidade

No AWS Learn Lab, a arquitetura é deliberadamente minimalista: uma única EC2 (sem Auto Scaling), RDS `db.t3.micro` single-AZ e tráfego direto no DNS público da instância. Esses limites existem tanto pelas permissões do Lab (LabRole não cria ASGs, ACM, CloudFront ou Route 53 de forma confiável) quanto pelo custo do crédito educacional.

Em um ambiente de produção real, a evolução seria:

- **Auto Scaling Group** atrás de um **Application Load Balancer**, com Launch Template a partir da AMI atual e target groups por instância; no Terraform, isso significa adicionar recursos `aws_launch_template`, `aws_autoscaling_group`, `aws_lb` e `aws_lb_target_group` no módulo `compute`, além de health checks no ALB.
- **RDS Multi-AZ** (`multi_az = true`) com a mesma VPC, mais um `aws_db_parameter_group` ajustado ao Moodle; read replicas (`aws_db_instance` com `replicate_source_db`) para escalar leitura.
- **HTTPS via ACM + Route 53**: certificado no ACM e registro DNS apontando para o ALB — viável fora do Lab, onde o ACM deixa de ser bloqueado (o `MOODLE_WWWROOT` já é parametrizado, bastaria apontá-lo para o DNS do ALB).
- **Estado remoto** (backend S3 + DynamoDB) para permitir trabalho concorrente de equipe com locking.
- **Segredos gerenciados** (Secrets Manager/SSM) substituindo as variáveis sensíveis atuais, removendo-as do user data e do tfstate.

O caminho de migração é incremental: o wire-up modular atual (`networking → database → compute`) já isola cada camada, então o ALB/ASG entra como mudança no módulo `compute` e o Multi-AZ como flag no módulo `database`, sem reescrever a rede.

## Custo Estimado

| Serviço | Tipo/Configuração | Custo estimado (USD/mês) |
|---|---|---|
| EC2 | `t3.medium`, Linux, On-Demand, 730h (US$ 0,0416/h) | US$ 30,37 |
| Armazenamento EBS (EC2) | 20 GB gp3 (3.000 IOPS e 125 MB/s, sem custo extra) | US$ 1,60 |
| Transferência de dados | 10 GB de saída para a internet/mês | US$ 0,90 |
| RDS PostgreSQL | `db.t3.micro`, Single-AZ, 20 GB gp2, 730h, sem RDS Proxy | US$ 15,44 |
| IPv4 público da EC2 | 1 endereço em uso, US$ 0,005/h (730h) | US$ 3,65 |
| **Total estimado** | | **US$ 51,96/mês** (US$ 623,52 em 12 meses) |

> Valores tirados da [AWS Pricing Calculator](https://calculator.aws/) em 07/12/2026, na região `us-east-1`, com uso contínuo (730 h/mês) e sem custo inicial. A estimativa tem três serviços: Amazon EC2 (instância, EBS e transferência de saída, US$ 32,87), Amazon RDS for PostgreSQL (US$ 15,44) e Amazon VPC (IPv4 público, US$ 0,005/h, US$ 3,65). O RDS fica sem backup automático (`backup_retention_period = 0`), então não há custo de armazenamento de backup. No AWS Learn Lab o consumo real é limitado à janela do laboratório: mantendo a infraestrutura destruída (`terraform destroy`) ao final de cada sessão, o custo efetivo é uma fração do total mensal. Link da estimativa: <https://calculator.aws/#/estimate?id=65026ac1e50c2bef675e33d9ca041bc088549be4>.
