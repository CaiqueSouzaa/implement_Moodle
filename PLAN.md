# Plano de Implementação — Moodle Docker AWS Challenge

> Estado atual: Fases 0 a 4 do plano original concluídas (a maior parte do
> template já existia; a Fase 0 completou a raiz e os stubs). Suíte de testes:
> **61/61 passando**. Fase 5 em andamento: módulos `networking` e `database`
> implementados e validados; falta o módulo `compute` e o root module.
> Restam as entregas do aluno: Fases 5 (parcial) a 7.

## Fase 0 — Scaffolding da raiz ✅ CONCLUÍDA

- [x] `pyproject.toml` (pytest, hypothesis, pyyaml)
- [x] `.gitignore` com padrões sensíveis literais exigidos pelos testes
      (`terraform.tfstate`, `terraform.tfstate.backup`, `id_rsa`, `*.tfvars`,
      `.env`, `*.pem`, `*.key`)
- [x] `LICENSE` (MIT)
- [x] `CHALLENGE.md` (objetivos, entregas, restrições do Learn Lab)
- [x] `terraform/versions.tf` (Terraform >= 1.5, provider AWS ~> 5.0)

## Fase 1 — Ambiente Docker local ✅ JÁ EXISTIA

- [x] `docker/.env.example`, `docker/Dockerfile` (extensões PHP), `docker/docker-compose.yml`
- [x] `scripts/health-check.sh` (3 verificações, 3 tentativas, intervalo 30s)
- [x] **Pendente (validação manual):** `docker compose up -d` +
      `./scripts/health-check.sh http://localhost:8080`

## Fase 2 — Documentação ✅ JÁ EXISTIA

- [x] `docs/architecture.md`, `architecture-design-template.md`,
      `aws-learn-lab-setup.md`, `terraform-guide.md`, `troubleshooting.md`,
      `evaluation-rubric.md`, `security-practices.md`, `img/`

## Fase 3 — Testes ✅ JÁ EXISTIA (Fase 0 completou os gaps)

- [x] Suíte completa em `tests/` (9 arquivos, 61 testes)
- [x] Stubs `compute`/`database` criados (main/variables/outputs + user_data.sh)
- [x] `# TODO:` adicionados aos 3 arquivos do módulo `networking`

## Fase 4 — CI/CD ✅ JÁ EXISTIA

- [x] `terraform-validate.yml`, `docker-lint.yml`, `health-check.yml` (funcionais)
- [x] `terraform-plan.yml` (stub com TODO — implementação é entrega do aluno)

## Fase 5 — Terraform (entrega obrigatória do aluno) ⬜ PENDENTE

**Já implementado:**
- [x] `terraform/modules/networking/` — completo e funcional
      (VPC, subnets, IGW, route tables, SGs). Revisar: `ssh_allowed_cidr`
      default `0.0.0.0/0` deve ser restrito ao IP do aluno no apply.

**A implementar:**
- [x] `terraform/modules/database/` — CONCLUÍDO (commit `8f92c5c`):
      `aws_db_subnet_group` (2 AZs privadas, validação de 2 IDs distintos),
      `aws_db_instance` PostgreSQL 15 `db.t3.micro` 20 GB gp2,
      `publicly_accessible = false`, senha via variável `sensitive`
      (validada com `terraform init` + `validate` reais)
- [ ] `terraform/modules/compute/` — EC2 `t3.medium` Amazon Linux 2023,
      data source do IAM role `LabRole`, `aws_key_pair`, `user_data.sh`
      via `templatefile()` (instala Docker e sobe o compose apontando para o
      RDS — consumir `db_address`/`db_port` do módulo database)
- [ ] Root module `terraform/` — `main.tf`, `variables.tf`, `outputs.tf`,
      `providers.tf` (region do Learn Lab) instanciando os 3 módulos
- [ ] `terraform.tfvars.example` com os valores documentados
      (incluindo `db_password` via TF_VAR, sem valor real)
- [ ] `terraform fmt` + `terraform validate` locais (mesma checagem do CI)
      — já praticado no módulo database; repetir no root module
- [ ] Restrições: nada de `aws_route53_*`, `aws_acm_*`, `aws_cloudfront_*`,
      `aws_iam_user`, `aws_iam_role`

## Fase 6 — Deploy e validação no AWS Learn Lab ⬜ PENDENTE

- [ ] Configurar credenciais temporárias (variáveis de ambiente ou `aws configure`)
- [ ] `terraform init` → `plan` (revisar) → `apply`
- [ ] Health check contra o DNS público do EC2:
      `./scripts/health-check.sh http://ec2-XX-XX-XX-XX.<region>.compute.amazonaws.com`
- [ ] Confirmar que o RDS responde apenas pelo SG da EC2
- [ ] Implementar o workflow `terraform-plan.yml` (secrets
      `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`) e remover o TODO

## Fase 7 — Entrega final ⬜ PENDENTE

- [ ] Preencher `docs/architecture-design.md` a partir do template
      (**critério eliminatório**)
- [ ] Rubrica de ponta a ponta: testes verdes, CI verde, Moodle acessível na AWS
- [ ] `terraform destroy` ao final da validação para liberar recursos do Learn Lab

## Ordem de execução sugerida (a partir daqui)

1. Fase 5 — implementar o módulo `compute` (último módulo pendente) e depois o
   root module que instancia networking + compute + database
2. Fase 6 — deploy no Learn Lab e health check remoto
3. Fase 7 — desenho de arquitetura e entrega
