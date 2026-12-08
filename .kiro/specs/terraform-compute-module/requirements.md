# Requirements Document

## Introduction

This document describes the requirements for the `terraform/modules/compute` Terraform module as it is currently implemented. The module provisions an Amazon EC2 instance running Moodle on AWS, within the constraints of the AWS Academy Learner Lab environment. It creates an SSH key pair, launches the instance with a bootstrap script, and exposes the instance's public DNS and ID as outputs. No changes to the existing implementation are proposed.

## Glossary

- **Compute_Module**: The Terraform module located at `terraform/modules/compute/`, responsible for creating the EC2 instance and SSH key pair.
- **EC2_Instance**: The `aws_instance.moodle` resource that runs Moodle inside Docker on Amazon Linux 2023.
- **Key_Pair**: The `aws_key_pair.moodle` resource that registers the operator's public SSH key with AWS.
- **AMI_Data_Source**: The `data.aws_ami.al2023` data source that resolves the most-recent Amazon Linux 2023 x86_64 AMI published by Amazon.
- **LabInstanceProfile_Data_Source**: The `data.aws_iam_instance_profile.lab_role` data source that resolves the pre-existing `LabInstanceProfile` IAM instance profile in the Learner Lab account.
- **User_Data_Script**: The `user_data.sh` file rendered by `templatefile()` and executed on first boot of the EC2_Instance.
- **RDS_Endpoint**: The `host:port` string output by the `database` module and passed into the Compute_Module as `rds_endpoint`.
- **Learner_Lab**: The AWS Academy sandbox environment used for this project; it enforces specific service restrictions detailed below.

---

## Requirements

### Requirement 1: Data Sources

**User Story:** As a Terraform operator, I want the module to resolve the AMI and IAM instance profile through data sources, so that no restricted IAM resources are created and the latest Amazon Linux 2023 image is always used.

#### Acceptance Criteria

1. THE Compute_Module SHALL resolve the EC2 AMI using `data.aws_ami` with `most_recent = true`, owner `"amazon"`, and a name filter matching `"al2023-ami-2023.*-x86_64"`.
2. THE Compute_Module SHALL resolve the IAM instance profile using `data.aws_iam_instance_profile` with `name = "LabInstanceProfile"`.
3. THE Compute_Module SHALL NOT declare any `resource "aws_iam_role"`, `resource "aws_iam_user"`, or `resource "aws_iam_instance_profile"` blocks.
4. IF the `LabInstanceProfile` instance profile does not exist in the account, THEN THE Compute_Module SHALL fail during the plan phase with a data source resolution error.

---

### Requirement 2: SSH Key Pair

**User Story:** As a Terraform operator, I want an SSH key pair registered with AWS, so that I can connect to the EC2 instance for debugging.

#### Acceptance Criteria

1. THE Compute_Module SHALL create an `aws_key_pair` resource with `key_name` set to `"${var.project_name}-key"`.
2. THE Key_Pair SHALL use `var.ec2_public_key` as its `public_key` value.
3. THE EC2_Instance SHALL reference the Key_Pair via `key_name = aws_key_pair.moodle.key_name`.

---

### Requirement 3: EC2 Instance Configuration

**User Story:** As a Terraform operator, I want an EC2 instance provisioned with the correct AMI, instance type, networking, and storage, so that Moodle runs reliably in the Learner Lab environment.

#### Acceptance Criteria

1. THE EC2_Instance SHALL use the AMI resolved by the AMI_Data_Source.
2. THE EC2_Instance SHALL use `var.instance_type` as its instance type, which defaults to `"t3.medium"`.
3. THE EC2_Instance SHALL be placed in the subnet identified by `var.public_subnet_id`.
4. THE EC2_Instance SHALL be associated with the security group identified by `var.ec2_security_group`.
5. THE EC2_Instance SHALL attach the IAM instance profile resolved by the LabInstanceProfile_Data_Source.
6. THE EC2_Instance SHALL have a root EBS volume of type `gp3` with a size of exactly `20` GB.
7. THE EC2_Instance SHALL be tagged with `Name = "${var.project_name}-ec2"`.

---

### Requirement 4: Learner Lab Constraints

**User Story:** As a Terraform operator, I want the module to respect AWS Academy Learner Lab restrictions, so that `terraform apply` does not fail with `AccessDenied` errors.

#### Acceptance Criteria

1. THE Compute_Module SHALL NOT declare resource blocks for `aws_iam_role`, `aws_iam_user`, `aws_iam_instance_profile`, `aws_route53_record`, `aws_acm_certificate`, or `aws_cloudfront_distribution`.
2. THE Compute_Module SHALL access the EC2 instance using its auto-assigned public DNS hostname and HTTP on port 80, without Route 53, ACM, or CloudFront.
3. THE Compute_Module SHALL be deployable in the `us-east-1` region, which is the region enforced by the Learner Lab.

---

### Requirement 5: User Data Bootstrap Script

**User Story:** As a Terraform operator, I want the EC2 instance to install Docker and start Moodle automatically on first boot, so that no manual provisioning steps are required after `terraform apply`.

#### Acceptance Criteria

1. THE User_Data_Script SHALL install Docker Engine using `dnf -y install docker git` on Amazon Linux 2023.
2. THE User_Data_Script SHALL install Docker Compose v2 (version `2.32.4`) as a CLI plugin at `/usr/local/lib/docker/cli-plugins/docker-compose`.
3. THE User_Data_Script SHALL install Docker Buildx (version `0.17.0`) as a CLI plugin at `/usr/local/lib/docker/cli-plugins/docker-buildx`.
4. THE User_Data_Script SHALL enable and start the Docker service with `systemctl enable --now docker`.
5. THE User_Data_Script SHALL clone the repository specified by `var.repo_url` into `/opt/moodle` using `git clone --depth 1`.
6. THE User_Data_Script SHALL create `/opt/moodle/docker/.env` containing `MOODLE_DATABASE_HOST`, `MOODLE_DATABASE_PORT_NUMBER`, `MOODLE_DATABASE_NAME`, `MOODLE_DATABASE_USER`, `MOODLE_DATABASE_PASSWORD`, `MOODLE_USERNAME`, `MOODLE_PASSWORD`, and `MOODLE_SITE_NAME`.
7. THE User_Data_Script SHALL retrieve the instance's public DNS hostname from the EC2 Instance Metadata Service using IMDSv2 and append `MOODLE_WWWROOT=http://<public_dns>` to the `.env` file.
8. THE User_Data_Script SHALL set permissions `600` on the `.env` file.
9. THE User_Data_Script SHALL create `/opt/moodle/docker/docker-compose.prod.yml` defining a single `moodle` service listening on port `80:80`, using `env_file: .env` and a named volume `moodledata`.
10. THE User_Data_Script SHALL start Moodle by running `docker compose -f docker-compose.prod.yml up -d --build`.
11. THE User_Data_Script SHALL receive all RDS credentials and the Moodle admin password exclusively via `templatefile()` variable substitution; no credentials SHALL appear as hardcoded literals in the script file.

---

### Requirement 6: Input Variables

**User Story:** As a Terraform operator, I want all configurable parameters exposed as input variables, so that the module can be used from the root module without modifying source files.

#### Acceptance Criteria

1. THE Compute_Module SHALL accept a `project_name` variable of type `string` with default value `"moodle"`.
2. THE Compute_Module SHALL accept an `instance_type` variable of type `string` with default value `"t3.medium"`.
3. THE Compute_Module SHALL require a `public_subnet_id` variable of type `string` with no default value.
4. THE Compute_Module SHALL require an `ec2_security_group` variable of type `string` with no default value.
5. THE Compute_Module SHALL require an `ec2_public_key` variable of type `string` marked `sensitive = true`, containing the OpenSSH public key content.
6. THE Compute_Module SHALL require a `repo_url` variable of type `string` containing the HTTPS URL of the Git repository to clone.
7. THE Compute_Module SHALL require an `rds_endpoint` variable of type `string` in `host:port` format, whose `host` and `port` parts are split by the module using the `split()` function.
8. THE Compute_Module SHALL require a `db_name` variable of type `string`.
9. THE Compute_Module SHALL require a `db_username` variable of type `string` marked `sensitive = true`.
10. THE Compute_Module SHALL require a `db_password` variable of type `string` marked `sensitive = true`.
11. THE Compute_Module SHALL require a `moodle_password` variable of type `string` marked `sensitive = true`.
12. THE Compute_Module SHALL accept a `moodle_username` variable of type `string` with default value `"admin"`.
13. THE Compute_Module SHALL accept a `moodle_site_name` variable of type `string` with default value `"Moodle Challenge"`.

---

### Requirement 7: Outputs

**User Story:** As a Terraform operator, I want the module to export the EC2 instance's public DNS and instance ID, so that downstream scripts and other modules can reference them.

#### Acceptance Criteria

1. THE Compute_Module SHALL export an output named `ec2_public_dns` whose value is `aws_instance.moodle.public_dns`.
2. THE Compute_Module SHALL export an output named `ec2_instance_id` whose value is `aws_instance.moodle.id`.
3. THE Compute_Module SHALL NOT export any output whose value is derived from a variable marked `sensitive = true`.

---

### Requirement 8: Security and Credentials Handling

**User Story:** As a Terraform operator, I want sensitive values to be handled safely, so that credentials are never exposed in Terraform state output or the User Data script source.

#### Acceptance Criteria

1. THE Compute_Module SHALL mark `ec2_public_key`, `db_username`, `db_password`, and `moodle_password` as `sensitive = true` in their variable declarations.
2. THE User_Data_Script SHALL receive credentials only through `templatefile()` interpolation at plan/apply time and SHALL NOT contain any hardcoded credential literals.
3. THE Compute_Module SHALL NOT include any output block that references `var.ec2_public_key`, `var.db_username`, `var.db_password`, or `var.moodle_password`.
