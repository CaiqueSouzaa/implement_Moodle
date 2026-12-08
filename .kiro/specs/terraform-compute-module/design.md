# Design Document

## terraform/modules/compute — Technical Design

## Overview

The `compute` module provisions the application tier of the Moodle deployment on AWS. It creates a single Amazon EC2 instance inside the public subnet passed from the `networking` module, registers an SSH key pair, and bootstraps the instance on first boot by installing Docker, cloning the application repository, and starting the Moodle container connected to the external RDS PostgreSQL instance created by the `database` module.

The module targets the AWS Academy Learner Lab environment, which enforces several constraints: deployments must run in `us-east-1`, IAM resource creation is blocked (the pre-existing `LabInstanceProfile` must be used via a data source), and Route 53, ACM, and CloudFront are unavailable. As a result, Moodle is served over HTTP on port 80 using the EC2 instance's auto-assigned public DNS hostname.

## Architecture

The diagram below shows how data flows from Terraform variables through the bootstrap script to the running Moodle container.

```mermaid
flowchart TD
    TFVars["terraform.tfvars\n(sensitive variables)"]
    TF["Terraform root module\nmodule.compute"]
    TF_DS_AMI["data.aws_ami.al2023\n(most-recent AL2023 x86_64)"]
    TF_DS_IP["data.aws_iam_instance_profile.lab_role\n(LabInstanceProfile)"]
    KeyPair["aws_key_pair.moodle\n(SSH key pair)"]
    Template["templatefile()\nrenders user_data.sh"]
    EC2["aws_instance.moodle\n(t3.medium, gp3 20 GB\npublic subnet)"]
    Boot1["Boot: dnf install docker git\nDocker Compose v2 + Buildx"]
    Boot2["git clone --depth 1\n/opt/moodle"]
    Boot3["IMDSv2 → public DNS\nWrite /opt/moodle/docker/.env\nchmod 600"]
    Boot4["Write docker-compose.prod.yml"]
    Boot5["docker compose up -d --build"]
    Moodle["Moodle container\nport 80:80"]
    RDS["RDS PostgreSQL\n(external, private subnet)"]
    Outputs["Outputs\nec2_public_dns\nec2_instance_id"]

    TFVars --> TF
    TF --> Template
    TF_DS_AMI --> EC2
    TF_DS_IP --> EC2
    KeyPair --> EC2
    Template --> EC2
    EC2 --> Boot1
    Boot1 --> Boot2
    Boot2 --> Boot3
    Boot3 --> Boot4
    Boot4 --> Boot5
    Boot5 --> Moodle
    Moodle -->|MOODLE_DATABASE_HOST:PORT| RDS
    EC2 --> Outputs
```

## Components and Interfaces

### Data Sources

**`data.aws_ami.al2023`**

Resolves the most-recent Amazon Linux 2023 x86_64 AMI published by Amazon. Using a data source instead of a hardcoded AMI ID ensures the instance always launches with the latest patched image without requiring manual updates to the module.

| Attribute | Value |
|-----------|-------|
| `most_recent` | `true` |
| `owners` | `["amazon"]` |
| filter `name` | `"al2023-ami-2023.*-x86_64"` |

**`data.aws_iam_instance_profile.lab_role`**

Resolves the pre-existing `LabInstanceProfile` IAM instance profile. The Learner Lab account blocks creation of IAM roles, users, and instance profiles, so the module must reference the profile that the Lab environment provisions automatically. Attempting to look it up by the role name `"LabRole"` returns `NoSuchEntity`; the correct lookup name is `"LabInstanceProfile"`.

### Resources

**`aws_key_pair.moodle`**

Registers the operator's public SSH key with AWS so the EC2 instance can be accessed for debugging.

| Attribute | Value |
|-----------|-------|
| `key_name` | `"${var.project_name}-key"` |
| `public_key` | `var.ec2_public_key` (sensitive) |

The public key content arrives as a `sensitive = true` variable, which suppresses it from Terraform plan/apply output and prevents it from appearing in state file diffs shown to the user.

**`aws_instance.moodle`**

The core resource of the module. Configuration summary:

| Attribute | Value | Rationale |
|-----------|-------|-----------|
| `ami` | `data.aws_ami.al2023.id` | Always up-to-date AL2023 |
| `instance_type` | `var.instance_type` (default `t3.medium`) | Minimum viable size for Docker build + Moodle + PHP |
| `subnet_id` | `var.public_subnet_id` | Must be publicly reachable (no load balancer) |
| `vpc_security_group_ids` | `[var.ec2_security_group]` | Defined in the networking module |
| `iam_instance_profile` | `data.aws_iam_instance_profile.lab_role.name` | Required to interact with AWS services; Lab-mandated profile |
| `root_block_device.volume_type` | `gp3` | General-purpose SSD, no provisioned IOPS needed |
| `root_block_device.volume_size` | `20` GB | The Docker image build for Moodle does not fit in the default 8 GB AMI root volume |
| `tags.Name` | `"${var.project_name}-ec2"` | Consistent naming convention across modules |

## Data Models

### Input Variables

| Variable | Type | Sensitive | Default | Required |
|----------|------|-----------|---------|----------|
| `project_name` | `string` | No | `"moodle"` | No |
| `instance_type` | `string` | No | `"t3.medium"` | No |
| `public_subnet_id` | `string` | No | — | Yes |
| `ec2_security_group` | `string` | No | — | Yes |
| `ec2_public_key` | `string` | **Yes** | — | Yes |
| `repo_url` | `string` | No | — | Yes |
| `rds_endpoint` | `string` | No | — | Yes |
| `db_name` | `string` | No | — | Yes |
| `db_username` | `string` | **Yes** | — | Yes |
| `db_password` | `string` | **Yes** | — | Yes |
| `moodle_password` | `string` | **Yes** | — | Yes |
| `moodle_username` | `string` | No | `"admin"` | No |
| `moodle_site_name` | `string` | No | `"Moodle Challenge"` | No |

The `rds_endpoint` variable carries the value in `host:port` format as output by the `database` module. The module splits it using `split(":", var.rds_endpoint)` to pass `db_host` and `db_port` as separate `templatefile()` variables.

### Outputs

| Output | Source | Purpose |
|--------|--------|---------|
| `ec2_public_dns` | `aws_instance.moodle.public_dns` | Health check URL (`./scripts/health-check.sh http://<dns>`) and `MOODLE_WWWROOT` base |
| `ec2_instance_id` | `aws_instance.moodle.id` | Reference for post-deploy operations (SSM sessions, describe-instances, etc.) |

Neither output is derived from a sensitive variable, so both are safe to reference in the root module and in CI pipeline output.

### Credential Flow

Credentials travel from the operator's local environment to the running container through these steps:

1. The operator places `db_username`, `db_password`, `moodle_password`, and `ec2_public_key` in `terraform.tfvars`. Terraform marks them sensitive, suppressing their values from CLI output.
2. The root module forwards them to the `compute` module as variable arguments.
3. During plan/apply, `templatefile()` reads `user_data.sh` and substitutes the template placeholders `${db_host}`, `${db_port}`, `${db_name}`, `${db_username}`, `${db_password}`, `${moodle_username}`, `${moodle_password}`, `${moodle_site_name}`, and `${repo_url}` with their resolved values.
4. The rendered script is Base64-encoded and stored as the `user_data` attribute of `aws_instance.moodle` in Terraform state. Access to the state file should be restricted accordingly.
5. On first boot the script writes all credentials to `/opt/moodle/docker/.env` and immediately sets file permissions to `600` (owner-read/write only).
6. The `docker compose` invocation passes `.env` to the Moodle container via `env_file`, making the variables available inside the container without exposing them on the process command line.
7. No credential appears in any Terraform output block or in the plan/apply terminal output.

> **Note on user_data in state**: Terraform stores the rendered `user_data` (including credentials) in the state file. The state should be stored in an encrypted backend (e.g., S3 with server-side encryption and a KMS key) in production use. In the Learner Lab context this is a known accepted risk.

## Error Handling

| Failure scenario | Behaviour |
|------------------|-----------|
| `LabInstanceProfile` does not exist | `terraform plan` fails with a data source resolution error (`NoSuchEntity`). No resources are created. |
| No AL2023 AMI matches the filter | `terraform plan` fails with a data source error. No resources are created. |
| `user_data.sh` fails at runtime | The EC2 instance boots but Moodle is not available. Logs are accessible via `sudo journalctl -u cloud-init` or `/var/log/cloud-init-output.log` on the instance. |
| RDS unreachable from EC2 | Moodle container starts but cannot connect to the database. The Moodle web UI shows a database connection error. The security groups between the EC2 and RDS must allow traffic on the PostgreSQL port. |
| `repo_url` is invalid or inaccessible | The `git clone` step in `user_data.sh` fails and the script exits due to `set -euo pipefail`. Moodle is not deployed. |

## Testing Strategy

This module is Infrastructure as Code (Terraform HCL). Property-based testing is not applicable — the module is declarative configuration rather than a function with varied input/output behaviour. The appropriate testing strategies are:

### Static Validation

- **`terraform validate`**: Confirms the HCL syntax is valid and all required variables are declared. Run in CI on every pull request (see `.github/workflows/terraform-validate.yml`).
- **`terraform plan`**: Confirms the module can resolve data sources and produce a valid execution plan against the target AWS account. Run in CI when credentials are available (see `.github/workflows/terraform-plan.yml`).
- **`tflint`** (optional): Lints for style issues, deprecated attributes, and type mismatches beyond what `validate` catches.

### Snapshot / Structural Tests

- Use **Terratest** or the [Terraform Testing Framework](https://developer.hashicorp.com/terraform/language/tests) to assert that:
  - The plan creates exactly the expected resource types (`aws_key_pair`, `aws_instance`).
  - The `aws_instance` root block device has `volume_size = 20` and `volume_type = "gp3"`.
  - The `tags` map contains `Name = "moodle-ec2"`.
  - No IAM resource blocks appear in the plan output.
  - Sensitive variable values do not appear in the plan's JSON output.

### Integration / Smoke Tests

- Deploy the module in the Learner Lab and run `./scripts/health-check.sh http://<ec2_public_dns>` to verify that Moodle returns HTTP 200 on port 80.
- SSH into the instance and confirm that `/opt/moodle/docker/.env` has permissions `600` and that the `moodle` Docker container is running (`docker ps`).
- These are run manually or as a post-deploy step in CI; they require a live AWS environment and are not suitable for automated PR checks.
