# TODO: (aluno) revise os defaults e informe usuário e senha via terraform.tfvars
# (arquivo ignorado pelo .gitignore) ou pelas variáveis de ambiente
# TF_VAR_db_username e TF_VAR_db_password.
variable "project_name" {
  description = "Prefixo usado no nome e nas tags dos recursos do banco."
  type        = string
  default     = "moodle"
}

variable "subnet_ids" {
  description = "IDs das duas subnets privadas (AZs distintas), exigência do aws_db_subnet_group."
  type        = list(string)

  validation {
    condition     = length(var.subnet_ids) == 2 && length(distinct(var.subnet_ids)) == 2
    error_message = "Informe exatamente 2 subnet_ids distintos (subnets privadas em AZs diferentes)."
  }
}

variable "security_group_id" {
  description = "ID do Security Group do RDS (ingresso 5432 apenas a partir do SG da EC2)."
  type        = string
}

variable "db_name" {
  description = "Nome do banco de dados criado no RDS (deve casar com MOODLE_DATABASE_NAME do compose)."
  type        = string
  default     = "moodle"
}

variable "db_username" {
  description = "Usuário de acesso ao banco (deve casar com MOODLE_DATABASE_USER do compose). Informe via TF_VAR_db_username ou terraform.tfvars (fora do git)."
  type        = string
  sensitive   = true
}

variable "db_password" {
  description = "Senha do usuário do banco. Informe via TF_VAR_db_password ou terraform.tfvars (fora do git)."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.db_password) >= 8
    error_message = "A senha do RDS deve ter no mínimo 8 caracteres."
  }
}

variable "instance_class" {
  description = "Classe da instância RDS. O desafio exige db.t3.micro."
  type        = string
  default     = "db.t3.micro"
}

variable "allocated_storage" {
  description = "Armazenamento alocado em GB. O desafio exige 20 GB."
  type        = number
  default     = 20

  validation {
    condition     = var.allocated_storage >= 20
    error_message = "O desafio exige no mínimo 20 GB de armazenamento."
  }
}

variable "engine_version" {
  description = "Versão principal do PostgreSQL. O desafio exige 15 (mesma major do postgres:15 local)."
  type        = string
  default     = "15"
}
