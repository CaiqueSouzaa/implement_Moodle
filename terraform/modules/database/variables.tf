# TODO: Informe db_username e db_password pelo terraform.tfvars (fora do git).
variable "project_name" {
  description = "Prefixo usado no nome e nas tags dos recursos do banco."
  type        = string
  default     = "moodle"
}

variable "private_subnet_ids" {
  description = "IDs das duas subnets privadas (AZs distintas) do subnet group."
  type        = list(string)
}

variable "rds_security_group" {
  description = "ID do Security Group do RDS (porta 5432 apenas a partir do SG da EC2)."
  type        = string
}

variable "db_name" {
  description = "Nome do banco de dados criado no RDS."
  type        = string
  default     = "moodle"
}

variable "db_username" {
  description = "Usuário master do banco de dados RDS (sensível)."
  type        = string
  sensitive   = true
}

variable "db_password" {
  description = "Senha master do banco de dados RDS (sensível). Use senha forte."
  type        = string
  sensitive   = true
}
