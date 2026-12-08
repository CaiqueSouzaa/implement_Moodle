# Implementation Plan: terraform-compute-module

## Overview

Implements the `terraform/modules/compute` module step by step, following the design document. Each task corresponds to a discrete file or resource block that already exists in the module. Task 8 verifies the final state with `terraform fmt -check` and `terraform validate`.

## Tasks

- [x] 1. Declare the `LabInstanceProfile` data source in `main.tf`
  - Add `data "aws_iam_instance_profile" "lab_role"` with `name = "LabInstanceProfile"` to `terraform/modules/compute/main.tf`
  - This avoids creating any IAM resource blocks, satisfying the Learner Lab restriction
  - _Requirements: 1.2, 1.3, 4.1_

- [x] 2. Declare the Amazon Linux 2023 AMI data source in `main.tf`
  - Add `data "aws_ami" "al2023"` with `most_recent = true`, `owners = ["amazon"]`, and a `filter` on `name` matching `"al2023-ami-2023.*-x86_64"`
  - _Requirements: 1.1_

- [x] 3. Declare input variables in `variables.tf`
  - Create `terraform/modules/compute/variables.tf` with all thirteen variables: `project_name` (default `"moodle"`), `instance_type` (default `"t3.medium"`), `public_subnet_id`, `ec2_security_group`, `ec2_public_key` (`sensitive = true`), `repo_url`, `rds_endpoint`, `db_name`, `db_username` (`sensitive = true`), `db_password` (`sensitive = true`), `moodle_password` (`sensitive = true`), `moodle_username` (default `"admin"`), `moodle_site_name` (default `"Moodle Challenge"`)
  - _Requirements: 6.1–6.13, 8.1_

- [x] 4. Create the `user_data.sh` bootstrap script
  - Create `terraform/modules/compute/user_data.sh` with `set -euo pipefail`
  - [x] 4.1 Install Docker Engine and Git
    - Add `dnf -y install docker git`
    - _Requirements: 5.1_
  - [x] 4.2 Install Docker Compose v2 and Buildx as CLI plugins
    - Create `/usr/local/lib/docker/cli-plugins/` and download `docker-compose` v2.32.4 and `docker-buildx` v0.17.0 from their respective GitHub releases; `chmod +x` both binaries
    - _Requirements: 5.2, 5.3_
  - [x] 4.3 Enable and start the Docker service
    - Add `systemctl enable --now docker`
    - _Requirements: 5.4_
  - [x] 4.4 Clone the application repository
    - Add `git clone --depth 1 "${repo_url}" /opt/moodle` using the `templatefile()` placeholder
    - _Requirements: 5.5_
  - [x] 4.5 Write the `.env` file with RDS credentials and Moodle admin password
    - Write `/opt/moodle/docker/.env` using a heredoc; include `MOODLE_DATABASE_HOST`, `MOODLE_DATABASE_PORT_NUMBER`, `MOODLE_DATABASE_NAME`, `MOODLE_DATABASE_USER`, `MOODLE_DATABASE_PASSWORD`, `MOODLE_USERNAME`, `MOODLE_PASSWORD`, and `MOODLE_SITE_NAME` via `templatefile()` placeholders; no hardcoded credential literals
    - _Requirements: 5.6, 5.11, 8.2_
  - [x] 4.6 Retrieve the public DNS via IMDSv2 and append `MOODLE_WWWROOT`
    - Obtain an IMDSv2 token with `curl -X PUT` and use it to fetch `public-hostname`; append `MOODLE_WWWROOT=http://<public_dns>` to `.env`; set `chmod 600 .env`
    - _Requirements: 5.7, 5.8_
  - [x] 4.7 Write `docker-compose.prod.yml` and start Moodle
    - Write `/opt/moodle/docker/docker-compose.prod.yml` with a single `moodle` service on port `80:80`, `env_file: .env`, and a named volume `moodledata`; run `docker compose -f docker-compose.prod.yml up -d --build`
    - _Requirements: 5.9, 5.10_

- [x] 5. Declare `aws_key_pair.moodle` and `aws_instance.moodle` in `main.tf`
  - [x] 5.1 Add `aws_key_pair.moodle`
    - Set `key_name = "${var.project_name}-key"` and `public_key = var.ec2_public_key`
    - _Requirements: 2.1, 2.2_
  - [x] 5.2 Add `aws_instance.moodle`
    - Set `ami` from the AMI data source, `instance_type = var.instance_type`, `subnet_id = var.public_subnet_id`, `vpc_security_group_ids = [var.ec2_security_group]`, `key_name = aws_key_pair.moodle.key_name`, `iam_instance_profile = data.aws_iam_instance_profile.lab_role.name`
    - Set `user_data = templatefile("${path.module}/user_data.sh", { repo_url, db_host (split), db_port (split), db_name, db_username, db_password, moodle_username, moodle_password, moodle_site_name })`
    - Add `root_block_device` with `volume_type = "gp3"` and `volume_size = 20`
    - Add `tags = { Name = "${var.project_name}-ec2" }`
    - _Requirements: 2.3, 3.1–3.7, 6.7_

- [x] 6. Declare outputs in `outputs.tf`
  - Create `terraform/modules/compute/outputs.tf` with `ec2_public_dns = aws_instance.moodle.public_dns` and `ec2_instance_id = aws_instance.moodle.id`
  - Neither output derives from a sensitive variable
  - _Requirements: 7.1–7.3, 8.3_

- [x] 7. Checkpoint — verify static analysis passes
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Run final static validation
  - [x] 8.1 Run `terraform fmt -check` in `terraform/modules/compute/`
    - Confirm all `.tf` files are formatted according to the canonical Terraform style; fix any formatting issues found
    - _Requirements: 3.1–3.7, 6.1–6.13_
  - [x] 8.2 Run `terraform validate` in `terraform/modules/compute/`
    - Confirm HCL syntax is valid, all required variables are declared, and all references resolve; fix any validation errors found
    - _Requirements: 1.1–1.4, 2.1–2.3, 3.1–3.7, 5.1–5.11, 6.1–6.13, 7.1–7.3_

## Notes

- No property-based tests are included: the design document explicitly states that property-based testing is not applicable to this declarative IaC module
- The module is already implemented; these tasks document the implementation steps for traceability and can be used to verify the module from scratch
- The final verification tasks (8.1, 8.2) require the AWS CLI and Terraform to be installed and configured for `us-east-1`; `terraform validate` can run without live AWS credentials when using `-no-color` and no plan is generated

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1", "2", "3"] },
    { "id": 1, "tasks": ["4.1"] },
    { "id": 2, "tasks": ["4.2", "4.3"] },
    { "id": 3, "tasks": ["4.4"] },
    { "id": 4, "tasks": ["4.5"] },
    { "id": 5, "tasks": ["4.6"] },
    { "id": 6, "tasks": ["4.7"] },
    { "id": 7, "tasks": ["5.1"] },
    { "id": 8, "tasks": ["5.2"] },
    { "id": 9, "tasks": ["6"] },
    { "id": 10, "tasks": ["7"] },
    { "id": 11, "tasks": ["8.1", "8.2"] }
  ]
}
```
