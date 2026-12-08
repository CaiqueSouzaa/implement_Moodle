# TODO: Os valores sensíveis chegam do terraform.tfvars pelo main.tf raiz.
variable "project_name" {
  description = "Prefixo usado no nome e nas tags dos recursos de compute."
  type        = string
  default     = "moodle"
}

variable "instance_type" {
  description = "Tipo da instância EC2."
  type        = string
  default     = "t3.medium"
}

variable "public_subnet_id" {
  description = "ID da subnet pública onde a EC2 é criada."
  type        = string
}

variable "ec2_security_group" {
  description = "ID do Security Group da EC2."
  type        = string
}

variable "ec2_public_key" {
  description = "Conteúdo da chave pública no formato OpenSSH (ex: ssh-rsa AAAA...). Usada para criar o recurso aws_key_pair."
  type        = string
  sensitive   = true
}

variable "repo_url" {
  description = "URL HTTPS do fork (com a pasta docker/) clonado no boot da EC2."
  type        = string
}

variable "rds_endpoint" {
  description = "Endpoint do RDS (host:porta), saída do módulo database."
  type        = string
}

variable "db_name" {
  description = "Nome do banco de dados no RDS."
  type        = string
}

variable "db_username" {
  description = "Usuário master do banco de dados RDS (sensível)."
  type        = string
  sensitive   = true
}

variable "db_password" {
  description = "Senha master do banco de dados RDS (sensível)."
  type        = string
  sensitive   = true
}

variable "moodle_password" {
  description = "Senha do administrador do Moodle (sensível)."
  type        = string
  sensitive   = true
}

variable "moodle_username" {
  description = "Usuário administrador do Moodle (MOODLE_USERNAME no .env)."
  type        = string
  default     = "admin"
}

variable "moodle_site_name" {
  description = "Nome exibido no site Moodle (MOODLE_SITE_NAME no .env)."
  type        = string
  default     = "Moodle Challenge"
}
