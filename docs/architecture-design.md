# Design de Arquitetura

## Visão Geral

A infraestrutura publica o Moodle 4.1 na AWS, dentro das restrições do AWS Learn Lab, e é toda provisionada com Terraform na região `us-east-1`. Os serviços criados são: uma VPC com uma subnet pública e duas privadas, um Internet Gateway com a route table pública, dois Security Groups, uma instância EC2 `t3.medium` com Amazon Linux 2023 e um banco RDS PostgreSQL 15 `db.t3.micro`.

O Moodle roda em Docker na EC2. No primeiro boot, o `user_data.sh` (renderizado pelo `templatefile()` do módulo `compute`) instala o Docker pelo `dnf`, instala o Docker Compose v2 e o buildx como plugins, clona o fork em `/opt/moodle`, grava o `.env` com os dados de conexão do RDS e com o `MOODLE_WWWROOT` (o DNS público da instância, lido do metadata service), escreve um Compose só com o serviço `moodle` na porta 80 e executa `docker compose up -d --build`. A imagem é a mesma do ambiente local (`docker/Dockerfile`); o entrypoint dela gera o `config.php` a partir das variáveis `MOODLE_DATABASE_*` e, na primeira execução, instala o banco pela CLI do Moodle, sem o instalador web.

O Moodle se conecta ao RDS pelo endpoint privado, na porta 5432. O Security Group do RDS só aceita tráfego vindo do Security Group da EC2, o banco não tem IP público (`publicly_accessible = false`) e as subnets privadas não têm rota para a internet.

As decisões de alto nível foram: separar o código em três módulos (`networking`, `database` e `compute`) ligados pelo `main.tf` raiz; usar o instance profile `LabInstanceProfile` (role `LabRole`) por data source, porque o Learn Lab não permite criar recursos IAM; receber senhas e chave pública por variáveis `sensitive`, preenchidas no `terraform.tfvars` (fora do Git); e manter o estado do Terraform local, suficiente para o escopo do Lab.

## Diagrama de Arquitetura

![Diagrama de arquitetura da solução](img/diagrama-arquitetura.png)

O acesso segue o fluxo **Internet → Internet Gateway → route table pública → EC2 (Moodle em Docker) → RDS PostgreSQL**. A subnet privada 2 (`us-east-1b`) existe para cumprir a exigência do `aws_db_subnet_group` de duas AZs. Como o RDS é Single-AZ e o módulo `database` não fixa `availability_zone`, a AWS escolhe em qual das duas subnets privadas cria a instância; o diagrama a mostra na subnet privada 1 (`us-east-1a`) apenas como representação.

## Decisões de Design

| Componente | Escolha | Justificativa |
|---|---|---|
| Tipo de instância EC2 | `t3.medium` | 2 vCPUs e 4 GB de RAM atendem o Moodle em carga educacional e o build da imagem Docker; a família `t3` está disponível no Learn Lab com custo compatível com o crédito. |
| Engine do banco de dados | RDS PostgreSQL 15 | Mesma versão do `postgres:15` do ambiente Docker local, então o Moodle roda igual nos dois ambientes; o RDS PostgreSQL é suportado no Learn Lab. |
| Classe da instância RDS | `db.t3.micro` | Menor classe disponível; basta para a carga de estudo e consome menos crédito do Lab. |
| AMI da EC2 | Amazon Linux 2023 | AMI mantida pela AWS, com o Docker no repositório do `dnf`; o Terraform busca a versão mais recente com o data source `aws_ami`. |
| Topologia de rede | 1 subnet pública + 2 privadas | A EC2 fica na subnet pública para receber HTTP e SSH; o RDS fica isolado em subnet privada; a segunda AZ é obrigatória para o `aws_db_subnet_group`. |
| Acesso IAM na EC2 | `LabInstanceProfile` (role `LabRole`) via data source | O Learn Lab não permite criar IAM roles, policies nem instance profiles. Na conta do Lab, o instance profile da role `LabRole` se chama `LabInstanceProfile`; com `name = "LabRole"` o data source falha com `NoSuchEntity`. |
| Instalação do Moodle | Entrypoint da imagem com `install_database.php` | Sem ele, a imagem abre o instalador web e ignora as variáveis `MOODLE_DATABASE_*`; com ele, o Moodle sobe instalado e ligado ao banco (local ou RDS) sem passo manual. |
| URL do Moodle | `MOODLE_WWWROOT` com o DNS público da EC2 | O Moodle redireciona todo acesso para o `wwwroot`; o DNS só existe depois que a instância sobe, então o `user_data.sh` o lê do metadata service (IMDSv2). |
| Plugins do Docker | Compose v2.32.4 e buildx v0.17.0 | O Docker do `dnf` não traz o Compose v2 nem o buildx, e o `docker compose build` exige o buildx 0.17 ou mais novo. |
| Sem HTTPS | HTTP na porta 80 do DNS público da EC2 | ACM, CloudFront e Route 53 são bloqueados no Learn Lab. |
| Sem Auto Scaling | Uma única EC2 | O escopo educacional não exige alta disponibilidade e o Lab não cria Auto Scaling Groups de forma confiável. |
| Estado do Terraform | Local (backend padrão) | Basta para um único aluno; o backend S3 + DynamoDB é opcional no desafio. |

## Componentes

### VPC

VPC `moodle-vpc` com CIDR `10.0.0.0/16`, na região `us-east-1`, com `enable_dns_hostnames = true`. Esse atributo dá à EC2 o nome DNS público (`ec2-...compute-1.amazonaws.com`) usado como URL do Moodle e exportado no output `ec2_public_dns`. A resolução de nomes da VPC (`enable_dns_support`) fica no padrão, habilitada, e é ela que resolve o endpoint do RDS.

### Subnets

| Nome | Tipo | CIDR | AZ | Recurso |
|---|---|---|---|---|
| `moodle-public-subnet` | Pública (`map_public_ip_on_launch = true`) | `10.0.1.0/24` | `us-east-1a` | Instância EC2 |
| `moodle-private-subnet-1` | Privada | `10.0.2.0/24` | `us-east-1a` | DB subnet group (a AWS escolhe uma das duas para o RDS) |
| `moodle-private-subnet-2` | Privada | `10.0.3.0/24` | `us-east-1b` | DB subnet group (a AWS escolhe uma das duas para o RDS) |

### Internet Gateway e Route Table

O Internet Gateway `moodle-igw` está anexado à VPC. A route table pública `moodle-public-rt` tem a rota `0.0.0.0/0 → IGW` e está associada só à subnet pública. As subnets privadas não têm associação explícita e usam a route table principal da VPC, que só tem a rota local `10.0.0.0/16`; por isso o RDS não tem caminho para a internet.

### Security Group — EC2

`moodle-ec2-sg`. Entrada: TCP 80 de `0.0.0.0/0` (acesso HTTP ao Moodle) e TCP 22 apenas do CIDR informado em `ssh_allowed_cidr` (o IP do aluno, ex.: `203.0.113.10/32`). Saída: liberada, para o `dnf`, o download dos plugins do Docker e da imagem base, o clone do fork e a conexão com o RDS.

### Security Group — RDS

`moodle-rds-sg`. Entrada: apenas TCP 5432 com origem no Security Group da EC2 (referência entre SGs, não CIDR). Sem regras de saída: o Security Group é stateful, então as respostas às conexões da EC2 passam sem regra explícita.

### Instância EC2

`t3.medium` com a AMI Amazon Linux 2023 mais recente (data source `aws_ami`), na subnet pública e com IP público. Usa o key pair `moodle-key`, criado a partir da variável `ec2_public_key`, e o instance profile `LabInstanceProfile` (role `LabRole`), lido por data source. O disco raiz tem 20 GB gp3, porque os 8 GB padrão da AMI ficam apertados para o build da imagem do Moodle.

No boot, o `user_data.sh`:

1. instala o Docker e o git pelo `dnf`;
2. instala o Docker Compose v2 (v2.32.4) e o buildx (v0.17.0) em `/usr/local/lib/docker/cli-plugins`;
3. habilita o serviço com `systemctl enable --now docker`;
4. clona o fork (`repo_url`) em `/opt/moodle`;
5. cria o `/opt/moodle/docker/.env` (modo 600) com host, porta, nome, usuário e senha do RDS, a senha do administrador do Moodle e o `MOODLE_WWWROOT` com o DNS público da instância;
6. escreve o `docker-compose.prod.yml`, só com o serviço `moodle` na porta 80 e o volume `moodledata`, e executa `docker compose up -d --build`.

Dentro do contêiner, o `moodle-entrypoint.sh` espera o RDS aceitar conexões, gera o `config.php`, instala o banco na primeira execução e entrega o processo ao Apache.

### RDS PostgreSQL

Instância `moodle-postgres`: engine PostgreSQL 15, classe `db.t3.micro`, 20 GB gp2, `multi_az = false` (Single-AZ) e `publicly_accessible = false`. Fica no DB subnet group `moodle-db-subnet-group`, formado pelas duas subnets privadas. Usuário e senha vêm das variáveis `db_username` e `db_password`. Como o ambiente é descartável, não há backup automático (`backup_retention_period = 0`) nem snapshot final (`skip_final_snapshot = true`), para o `terraform destroy` terminar sem passo manual.

## Segurança

- **Isolamento de rede:** o RDS fica em subnet privada, sem IP público e sem rota para a internet; só é alcançável de dentro da VPC.
- **Menor privilégio nos Security Groups:** o SG do RDS abre só a porta 5432 e só para o SG da EC2; na EC2, só as portas 80 e 22 estão abertas, e a 22 apenas para o CIDR do aluno.
- **Credenciais:** `db_username`, `db_password`, `moodle_password` e `ec2_public_key` são variáveis `sensitive = true`, sem valor padrão. Os valores ficam no `terraform.tfvars`, ignorado pelo `.gitignore`; o repositório só traz o `terraform.tfvars.example`, vazio. No workflow `terraform-plan.yml` eles vêm de secrets do GitHub. O `.env` gerado na EC2 tem modo 600.
- **SSH restrito:** `ssh_allowed_cidr` não tem valor padrão no módulo raiz e a descrição da variável avisa para usar o próprio IP em `/32`, nunca `0.0.0.0/0`.
- **IAM sem criação de recursos:** o instance profile `LabInstanceProfile` é lido por `data "aws_iam_instance_profile"`; o código não declara nenhum `aws_iam_*`, `aws_route53_*`, `aws_acm_*` ou `aws_cloudfront_*`.
- **Limitação conhecida:** as senhas do RDS e do administrador do Moodle vão renderizadas no user data da EC2 e ficam no `terraform.tfstate`. Quem pode ler o user data da instância ou o arquivo de estado vê esses valores; por isso o estado nunca é versionado. Fora do Lab, o caminho seria o AWS Secrets Manager ou o SSM Parameter Store, com as credenciais lidas no boot.

## Escalabilidade

No Learn Lab, a arquitetura é mínima de propósito: uma EC2 sem Auto Scaling, um RDS `db.t3.micro` Single-AZ e acesso direto pelo DNS público da instância. Os limites vêm das permissões do Lab (sem ACM, CloudFront e Route 53) e do crédito educacional.

Em produção, a evolução seria:

- **Auto Scaling Group atrás de um Application Load Balancer**, com Launch Template, o que no Terraform significa adicionar `aws_launch_template`, `aws_autoscaling_group`, `aws_lb`, `aws_lb_target_group` e `aws_lb_listener` no módulo `compute`. O `moodledata` precisaria ir para um armazenamento compartilhado (Amazon EFS), porque várias instâncias passariam a usá-lo ao mesmo tempo.
- **RDS Multi-AZ** (`multi_az = true` no módulo `database`) e, para leitura, réplicas com `replicate_source_db`.
- **HTTPS com ACM e Route 53**, com o certificado no ALB e o `MOODLE_WWWROOT` apontando para o domínio.
- **Estado remoto** em S3 com lock no DynamoDB, para mais de uma pessoa trabalhar no mesmo ambiente.

Como a rede, o banco e o compute já estão em módulos separados, o ALB e o Auto Scaling entram no módulo `compute` e o Multi-AZ é uma mudança no módulo `database`, sem reescrever a rede.

## Custo Estimado

| Serviço | Tipo/Configuração | Custo estimado (USD/mês) |
|---|---|---|
| EC2 | `t3.medium`, Linux, On-Demand, 730h (US$ 0,0416/h) | US$ 30,37 |
| RDS PostgreSQL | `db.t3.micro`, Single-AZ, 20 GB gp2, 730h | US$ 15,44 |
| Armazenamento EBS (EC2) | 20 GB gp3 | US$ 1,60 |
| Transferência de dados | 10 GB saída | US$ 0,90 |
| IPv4 público da EC2 | 1 endereço, US$ 0,005/h, 730h | US$ 3,65 |
| **Total estimado** | | **US$ 51,96** |

> Valores da [AWS Pricing Calculator](https://calculator.aws/) em 07/12/2026, região `us-east-1`, uso contínuo de 730 h/mês e sem custo inicial. Como o RDS não tem backup automático, não há custo de armazenamento de backup. No Learn Lab o gasto real fica limitado às horas em que a infraestrutura existe, porque ela é destruída (`terraform destroy`) ao fim de cada sessão.

Link da estimativa: <https://calculator.aws/#/estimate?id=65026ac1e50c2bef675e33d9ca041bc088549be4>
