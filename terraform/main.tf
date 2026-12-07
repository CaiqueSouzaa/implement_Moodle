# TODO: (aluno) revise os defaults de CIDR/AZ antes do apply e confirme que
# o wire-up abaixo reflete a arquitetura de networking -> database -> compute.

# ---------------------------------------------------------------------------
# Módulo de rede: VPC, subnet pública (EC2), 2 subnets privadas (RDS) e SGs.
# ---------------------------------------------------------------------------
module "networking" {
  source = "./modules/networking"

  project_name         = "moodle"
  vpc_cidr             = "10.0.0.0/16"
  public_subnet_cidr   = "10.0.1.0/24"
  private_subnet_cidrs = ["10.0.2.0/24", "10.0.3.0/24"]
  availability_zones   = ["us-east-1a", "us-east-1b"]
  ssh_allowed_cidr     = var.ssh_allowed_cidr
}

# ---------------------------------------------------------------------------
# Módulo de banco: RDS PostgreSQL nas subnets privadas, SG ingressando 5432
# apenas a partir do SG da EC2.
# ---------------------------------------------------------------------------
module "database" {
  source = "./modules/database"

  project_name      = "moodle"
  subnet_ids        = module.networking.private_subnet_ids
  security_group_id = module.networking.rds_security_group_id
  db_name           = "moodle"
  db_username       = var.db_username
  db_password       = var.db_password
}

# ---------------------------------------------------------------------------
# Módulo de compute: EC2 na subnet pública, key pair criado a partir do
# conteúdo da chave pública, user_data clona o fork e sobe o stack Docker
# apontando para o RDS.
# ---------------------------------------------------------------------------
module "compute" {
  source = "./modules/compute"

  project_name      = "moodle"
  subnet_id         = module.networking.public_subnet_id
  security_group_id = module.networking.ec2_security_group_id
  ec2_public_key    = var.ec2_public_key
  repo_url          = var.repo_url
  repo_branch       = var.repo_branch

  db_address  = module.database.db_address
  db_port     = module.database.db_port
  db_name     = module.database.db_name
  db_username = module.database.db_username
  db_password = var.db_password

  moodle_username  = "admin"
  moodle_password  = var.moodle_password
  moodle_site_name = "Moodle Challenge"
}
