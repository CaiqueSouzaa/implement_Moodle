# Design de Arquitetura

## Visão Geral

O objetivo desta infraestrutura é provisionar, de forma totalmente automatizada com Terraform, um ambiente Moodle 4.x na AWS, dentro das restrições de permissão do AWS Learn Lab. A solução publica o Moodle em uma instância EC2 `t3.medium` (Amazon Linux 2023) que executa Docker, e usa um banco de dados gerenciado RDS PostgreSQL 15 (`db.t3.micro`) hospedado em subnets privadas da VPC.

O Moodle roda como contêiner Docker na EC2: o script `user_data.sh` instala o Docker e o Docker Compose no primeiro boot, clona o fork do repositório do aluno (fornecido pela variável `repo_url`), injeta as credenciais do RDS via variáveis de ambiente e sobe o stack com `docker compose up -d`, expondo a aplicação na porta 80. O acesso externo acontece pelo DNS público da instância, sem HTTPS nativo — o Learn Lab impede o uso do ACM, e o `CHALLENGE.md` reconhece essa limitação.

A conexão com o banco atravessa apenas a rede privada da VPC: a EC2 consulta o RDS na porta 5432 por meio do endpoint privado, e o Security Group do RDS só aceita tráfego originado no Security Group da EC2. O RDS não tem IP público (`publicly_accessible = false`) e não existe rota de internet para as subnets privadas.

As decisões de alto nível que guiaram a implementação foram: código Terraform modular (`networking`, `database`, `compute`) com wire-up explícito no root; uso do `LabRole` como data source, já que o Learn Lab proíbe a criação de IAM roles; credenciais fornecidas exclusivamente por variáveis sensíveis (`TF_VAR_*`), sem hardcode; e estado do Terraform mantido localmente (backend padrão), suficiente para o escopo do Lab.

## Diagrama de Arquitetura

```mermaid
graph TD
    INTERNET["🌐 Internet"]

    subgraph VPC["VPC — 10.0.0.0/16 (us-east-1)"]
        IGW["Internet Gateway"]
        RT["Route Table Pública\n0.0.0.0/0 → IGW"]

        subgraph PublicSubnet["Subnet Pública — 10.0.1.0/24 (us-east-1a)"]
            SG_EC2["Security Group EC2\nIngresso: TCP 80 (0.0.0.0/0)\nIngresso: TCP 22 (CIDR do aluno)\nEgresso: liberado"]
            EC2["EC2 t3.medium — Amazon Linux 2023\nDocker Compose + Moodle 4.x\nuser_data clona o fork (repo_url)\nServindo na porta 80"]
        end

        subgraph PrivA["Subnet Privada — 10.0.2.0/24 (us-east-1a)"]
            RDS["RDS PostgreSQL 15\ndb.t3.micro\n20 GB gp2\npublicly_accessible = false"]
        end

        subgraph PrivB["Subnet Privada — 10.0.3.0/24 (us-east-1b)"]
            SNB["Membro do DB Subnet Group\n(sem instância ativa)"]
        end

        SG_RDS["Security Group RDS\nIngresso: TCP 5432\norigem: SG da EC2"]
    end

    LABROLE["LabRole — IAM Instance Profile\nvia data source"]

    INTERNET -->|"HTTP :80"| IGW
    IGW --> RT
    RT --> EC2
    EC2 -->|"PostgreSQL :5432 (privado)"| RDS
    RDS -.-> SNB
    EC2 -.->|"instance profile"| LABROLE
    SG_EC2 --- EC2
    SG_RDS --- RDS
```

O fluxo de acesso é: **Internet → IGW → Route Table pública → EC2 (Moodle/Docker) → RDS PostgreSQL** na rede privada. A subnet `10.0.3.0/24` (us-east-1b) existe apenas para satisfazer a exigência do `aws_db_subnet_group` de duas AZs distintas; o endpoint do RDS atende na subnet us-east-1a.

## Decisões de Design

| Componente | Escolha | Justificativa |
|---|---|---|
| Tipo de instância EC2 | `t3.medium` | 2 vCPUs e 4 GB de RAM cobrem os requisitos oficiais do Moodle 4.x para carga educacional; a família `t3` está disponível no AWS Learn Lab e o custo é compatível com o crédito do Lab. |
| Engine do banco de dados | RDS PostgreSQL 15 | Compatível com o ambiente Docker local (`postgres:15`) usado no desenvolvimento, garantindo paridade entre local e cloud; suportado no AWS Learn Lab. |
| Classe da instância RDS | `db.t3.micro` | Menor classe disponível (2 vCPUs compartilhados, 1 GB RAM), suficiente para carga de estudo e minimizando o consumo do crédito do Lab. |
| Armazenamento RDS | 20 GB gp2 | Espaço suficiente para o Moodle, plugins e dados de curso do escopo do desafio; gp2 é o padrão suportado sem configuração extra. |
| AMI da EC2 | Amazon Linux 2023 | AMI mantida pela AWS, com Docker instalável via `dnf`, footprint enxuto e alinhada à documentação de user data do template. |
| Topologia de rede | 1 subnet pública + 2 privadas | EC2 pública para acesso HTTP/SSH; RDS isolado em subnet privada; a segunda AZ (us-east-1b) é obrigatória para o `aws_db_subnet_group` do RDS. |
| Acesso IAM na EC2 | LabRole via data source | O AWS Learn Lab não permite criar IAM roles/policies/instance profiles; o `LabRole` pré-existente é referenciado com `data "aws_iam_instance_profile"`. |
| Sem HTTPS nativo | HTTP :80 no DNS público da EC2 | ACM e CloudFront são bloqueados no Learn Lab; o `CHALLENGE.md` orienta essa limitação para o ambiente educacional. |
| Sem Auto Scaling | EC2 única | O LabRole do Lab não cria Launch Templates/ASGs de forma confiável e o escopo educacional não exige HA. |
| Backend do Terraform | Estado local (padrão) | Suficiente para o escopo do Lab; a migração para S3 + DynamoDB (remote state) é opcional e documentada no repositório. |

## Componentes

### VPC

VPC com CIDR `10.0.0.0/16` na região `us-east-1`, com `enable_dns_hostnames = true` (necessário para o endpoint do RDS resolver pelo nome). Criada pelo módulo `networking`.

### Subnets

- **Pública** — `10.0.1.0/24`, AZ `us-east-1a`, `map_public_ip_on_launch = true`; hospeda a instância EC2.
- **Privada A** — `10.0.2.0/24`, AZ `us-east-1a`; hospeda a instância RDS PostgreSQL.
- **Privada B** — `10.0.3.0/24`, AZ `us-east-1b`; integra o DB Subnet Group (exigência de 2 AZs), sem instância ativa.

### Internet Gateway e Route Table

Internet Gateway anexado à VPC e Route Table pública com a rota `0.0.0.0/0 → IGW`, associada apenas à subnet pública. As subnets privadas não possuem rota para a internet, o que impede qualquer saída direta do RDS para fora da VPC.

### Security Group — EC2

Ingresso: TCP 80 aberto a `0.0.0.0/0` (acesso HTTP ao Moodle) e TCP 22 restrito ao CIDR do aluno (`var.ssh_allowed_cidr`, variável obrigatória — nunca `0.0.0.0/0`). Egresso liberado para permitir o pull de imagens Docker, o clone do fork via HTTPS e a conexão ao RDS.

### Security Group — RDS

Ingresso: apenas TCP 5432 com origem no Security Group da EC2 (referência SG-a-SG). Nenhuma outra porta ou origem é aceita; o banco não é alcançável diretamente da internet.

### Instância EC2

`t3.medium`, AMI Amazon Linux 2023, subnet pública `10.0.1.0/24`, key pair criado a partir do conteúdo da variável `ec2_public_key` e instance profile `LabRole` via data source. O `user_data.sh` instala Docker e Docker Compose v2, clona o fork do aluno (`repo_url`), exporta as credenciais do RDS e do administrador Moodle (`admin` / `TF_VAR_moodle_password`, site "Moodle Challenge") como variáveis de ambiente e executa `docker compose up -d`, servindo o Moodle na porta 80.

### RDS PostgreSQL

Instância `db.t3.micro`, engine PostgreSQL 15, armazenamento de 20 GB gp2, `publicly_accessible = false`, `multi_az = false`, sem senha em hardcode (usuário e senha via `TF_VAR_db_username` / `TF_VAR_db_password`), alocada no DB Subnet Group formado pelas duas subnets privadas. O acesso ocorre exclusivamente pelo endpoint privado na porta 5432.

## Segurança

- **Isolamento de rede** — o RDS fica em subnet privada, sem IP público e sem rota de internet; a única via de acesso é o tráfego interno da VPC originado na EC2.
- **Princípio do menor privilégio nos Security Groups** — o SG do RDS abre apenas a porta 5432 e apenas para o SG da EC2; o SSH da EC2 é restrito ao CIDR do aluno, nunca a `0.0.0.0/0`.
- **Gerenciamento de credenciais** — senhas e chaves (`db_password`, `moodle_password`, `ec2_public_key`, `db_username`) são variáveis Terraform marcadas `sensitive = true`, fornecidas via `TF_VAR_*`, sem valores padrão e sem hardcode em `.tf`, compose ou workflows. O `terraform.tfvars` real está no `.gitignore` e o repositório carrega apenas `terraform.tfvars.example`.
- **Acesso SSH restrito** — a variável obrigatória `ssh_allowed_cidr` força o aluno a informar o próprio IP (ex.: `203.0.113.10/32`) em vez de abrir a porta 22 ao mundo.
- **IAM sem criação de recursos** — o perfil `LabRole` é obtido por `data "aws_iam_instance_profile"`; nenhum `aws_iam_role`, `aws_iam_policy` ou instance profile é criado, respeitando as restrições do AWS Learn Lab.

## Escalabilidade

No AWS Learn Lab, a arquitetura é deliberadamente minimalista: uma única EC2 (sem Auto Scaling), RDS `db.t3.micro` single-AZ e tráfego direto no DNS público da instância. Esses limites existem tanto pelas permissões do Lab (LabRole não cria ASGs, ACM, CloudFront ou Route 53 de forma confiável) quanto pelo custo do crédito educacional.

Em um ambiente de produção real, a evolução seria:

- **Auto Scaling Group** atrás de um **Application Load Balancer**, com Launch Template a partir da AMI atual e target groups por instância; no Terraform, isso significa adicionar recursos `aws_launch_template`, `aws_autoscaling_group`, `aws_lb` e `aws_lb_target_group` no módulo `compute`, além de health checks no ALB.
- **RDS Multi-AZ** (`multi_az = true`) com a mesma VPC, plus um `aws_db_parameter_group` ajustado ao Moodle; read replicas (`aws_db_instance` com `replicate_source_db`) para escalar leitura.
- **HTTPS via ACM + Route 53**: certificado no ACM e registro DNS apontando para o ALB — viável fora do Lab, onde o ACM deixa de ser bloqueado.
- **Estado remoto** (backend S3 + DynamoDB) para permitir trabalho concorrente de equipe com locking.

O caminho de migração é incremental: o wire-up modular atual (`networking → database → compute`) já isola cada camada, então o ALB/ASG entra como mudança no módulo `compute` e o Multi-AZ como flag no módulo `database`, sem reescrever a rede.

## Custo Estimado

| Serviço | Tipo/Configuração | Custo estimado (USD/mês) |
|---|---|---|
| EC2 | `t3.medium`, On-Demand, 730h | ~US$ 30,40 |
| RDS PostgreSQL | `db.t3.micro`, 20 GB gp2, 730h | ~US$ 15,00 |
| Armazenamento EBS (EC2) | 20 GB gp3 | ~US$ 1,60 |
| Transferência de dados | 10 GB de saída/mês | ~US$ 0,90 |
| **Total estimado** | | **~US$ 47,90/mês** |

> Os valores acima consideram uso contínuo (730 h/mês) na região `us-east-1`. No AWS Learn Lab o consumo real é limitado à janela do laboratório: mantendo a infraestrutura destruída (`terraform destroy`) ao final de cada sessão, o custo efetivo é uma fração do total mensal. Refine a estimativa com a [AWS Pricing Calculator](https://calculator.aws/).
