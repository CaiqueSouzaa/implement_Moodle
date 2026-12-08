# TODO: Revise os CIDRs e as AZs abaixo antes do terraform apply.

# Rede: VPC, subnet pública (EC2), 2 subnets privadas (RDS), IGW, route table
# pública e security groups.
module "networking" {
  source = "./modules/networking"

  project_name         = "moodle"
  vpc_cidr             = "10.0.0.0/16"
  public_subnet_cidr   = "10.0.1.0/24"
  private_subnet_cidrs = ["10.0.2.0/24", "10.0.3.0/24"]
  availability_zones   = ["us-east-1a", "us-east-1b"]
  ssh_allowed_cidr     = var.ssh_allowed_cidr
}

# Banco: RDS PostgreSQL 15 nas subnets privadas.
module "database" {
  source = "./modules/database"

  project_name       = "moodle"
  private_subnet_ids = module.networking.private_subnet_ids
  rds_security_group = module.networking.rds_security_group_id
  db_name            = "moodle"
  db_username        = var.db_username
  db_password        = var.db_password
}

# Compute: EC2 na subnet pública; o user_data.sh sobe o Moodle apontando
# para o RDS.
module "compute" {
  source = "./modules/compute"

  project_name       = "moodle"
  public_subnet_id   = module.networking.public_subnet_id
  ec2_security_group = module.networking.ec2_security_group_id
  ec2_public_key     = var.ec2_public_key
  repo_url           = var.repo_url
  rds_endpoint       = module.database.rds_endpoint
  db_name            = "moodle"
  db_username        = var.db_username
  db_password        = var.db_password
  moodle_password    = var.moodle_password
}
