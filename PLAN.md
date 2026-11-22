# Plano de Implementação — Moodle Docker AWS Challenge

> Estado atual do repositório: apenas `README.md` e `tests/test_workflow_step_comments.py` existem.
> Tudo o mais descrito no README (docker, docs, workflows, scripts, testes) precisa ser criado,
> além das entregas obrigatórias do aluno (módulos Terraform e desenho de arquitetura).

## Fase 0 — Reconstruir o scaffolding do template

- [ ] `pyproject.toml` com dependências de teste (pytest, hypothesis, pyyaml)
- [ ] `.gitignore` com padrões de segurança (`.env`, `*.tfstate*`, `terraform.tfvars`, `.terraform/`, secrets)
- [ ] `LICENSE`
- [ ] `CHALLENGE.md` (objetivos, entregas, critérios)

## Fase 1 — Ambiente Docker local

- [ ] `docker/.env.example` com todas as variáveis documentadas (POSTGRES_PASSWORD, MOODLE_PASSWORD, etc.)
- [ ] `docker/Dockerfile` — imagem Moodle 4.x customizada com extensões PHP obrigatórias:
      `pgsql`, `gd`, `curl`, `xml`, `mbstring`, `zip`, `intl`, `soap`, `opcache` (validado por testes)
- [ ] `docker/docker-compose.yml` — Moodle + PostgreSQL 15:
      - porta `8080:80`
      - `depends_on` com `condition: service_healthy` para o Postgres
      - volumes nomeados: `db_data`, `moodle_data`, `moodle_www`
      - sem credenciais literais (usar `${VAR}` do `.env`) — exigência dos testes
- [ ] `scripts/health-check.sh` — 3 verificações (HTTP 200 na raiz, 200 em `/login/index.php`, string "Moodle"), 3 tentativas, intervalo 30s, diagnóstico por falha
- [ ] Validar: `docker compose up -d` e `./scripts/health-check.sh http://localhost:8080`

## Fase 2 — Documentação (`docs/`)

- [ ] `architecture.md` — arquitetura de referência (gabarito)
- [ ] `architecture-design-template.md` — template a preencher
- [ ] `aws-learn-lab-setup.md` — como obter credenciais temporárias + limitações (sem IAM, Route 53, ACM, CloudFront)
- [ ] `terraform-guide.md` — init/plan/apply/destroy com exemplos
- [ ] `troubleshooting.md` — problemas comuns (porta 8080, healthcheck do DB, credenciais expiradas)
- [ ] `evaluation-rubric.md` — critérios e pontuações
- [ ] `security-practices.md` — secrets, least privilege, estado do Terraform
- [ ] `img/` — diagramas

## Fase 3 — Testes (pytest + Hypothesis)

Reconstruir a suíte completa, cada propriedade mapeada a um requisito:

- [ ] `conftest.py` (fixture `repo_root`)
- [ ] `test_dockerfile_extensions.py` — extensões PHP obrigatórias
- [ ] `test_compose_no_hardcoded_creds.py` — nenhuma credencial literal no compose
- [ ] `test_gitignore_patterns.py` — padrões de segurança presentes
- [ ] `test_health_check.py` — comportamento do script (3 checagens, tentativas, exit codes)
- [ ] `test_terraform_module_structure.py` — módulos `networking`, `compute`, `database` com arquivos esperados
- [ ] `test_todo_comments.py` — TODOs onde a implementação é do aluno
- [ ] `test_architecture_template_sections.py` — seções do template de arquitetura
- [ ] `test_docs_exist.py` — existência dos documentos em `docs/`
- [ ] Rodar `pytest tests/ -v` até tudo passar

## Fase 4 — CI/CD (GitHub Actions)

- [ ] `terraform-validate.yml` — `terraform fmt -check` + `validate` em push/PR no `main`
- [ ] `docker-lint.yml` — hadolint no `docker/Dockerfile`
- [ ] `terraform-plan.yml` — stub com `# TODO:` (secrets `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`)
- [ ] `health-check.yml` — `workflow_dispatch` com input `moodle_url`
- [ ] Todo step `run:` com campo `name:` (exigência do teste existente)

## Fase 5 — Terraform (entrega obrigatória do aluno)

- [ ] `terraform/modules/networking/` — VPC, 1 subnet pública + 2 privadas (AZs distintas), IGW, route tables, SG do EC2 (80, 22), SG do RDS (5432 a partir do SG do EC2)
- [ ] `terraform/modules/compute/` — EC2 `t3.medium` (Amazon Linux 2023), data source do IAM role `LabRole`, `aws_key_pair`, `user_data.sh` via `templatefile()`
- [ ] `terraform/modules/database/` — subnet group (2 AZs privadas), RDS PostgreSQL 15 `db.t3.micro`, 20 GB, `publicly_accessible = false`
- [ ] `terraform/` raiz instanciando os 3 módulos (`main.tf`, `variables.tf`, `outputs.tf`, `providers.tf`, `versions.tf`)
- [ ] Backends/estado: arquivo local ou S3 se disponível no Learn Lab
- [ ] Restrições: nada de `aws_route53_*`, `aws_acm_*`, `aws_cloudfront_*`, `aws_iam_user`, `aws_iam_role`

## Fase 6 — Deploy e validação na AWS (Learn Lab)

- [ ] Configurar credenciais temporárias (`aws configure` ou variáveis de ambiente)
- [ ] `terraform init` → `plan` (revisar) → `apply`
- [ ] `user_data.sh` do EC2 deve instalar Docker e subir o mesmo compose do ambiente local
- [ ] Health check contra o DNS público do EC2: `./scripts/health-check.sh http://ec2-XX-XX-XX-XX.compute-1.amazonaws.com`
- [ ] Verificar SG: RDS acessível apenas pelo SG do EC2

## Fase 7 — Entrega final

- [ ] Preencher `docs/architecture-design.md` a partir do template (critério eliminatório)
- [ ] Implementar o workflow `terraform-plan.yml` (remover TODOs onde aplicável)
- [ ] Passar rubrica completa de ponta a ponta: testes verdes, CI verde, Moodle acessível na AWS
- [ ] `terraform destroy` ao final da validação para liberar recursos do Learn Lab

## Ordem de execução sugerida

1. Fases 0–1 (scaffolding + Docker local) — valida o stack de aplicação
2. Fase 3 (testes) — garantir que 1 e 4 satisfazem as propriedades
3. Fase 2 e 4 em paralelo — docs e CI
4. Fases 5–6 — infraestrutura e deploy
5. Fase 7 — documentação de arquitetura e entrega
