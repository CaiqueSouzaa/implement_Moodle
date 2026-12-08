# TODO: Preencha os valores no terraform.tfvars (fora do git), a partir do
# terraform.tfvars.example. Senhas e chaves nunca vão para o código.

variable "aws_region" {
  description = "Região AWS do Learn Lab."
  type        = string
  default     = "us-east-1"
}

variable "ec2_public_key" {
  description = "Conteúdo da chave pública no formato OpenSSH (ex: ssh-rsa AAAA...). Usada para criar o recurso aws_key_pair."
  type        = string
  sensitive   = true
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

variable "ssh_allowed_cidr" {
  description = "CIDR autorizado para acesso SSH à EC2. AVISO DE SEGURANÇA: restrinja ao seu próprio IP público (ex: 203.0.113.10/32); nunca use 0.0.0.0/0."
  type        = string
}

variable "moodle_password" {
  description = "Senha do administrador do Moodle (sensível)."
  type        = string
  sensitive   = true
}

variable "repo_url" {
  description = "URL HTTPS do seu fork (com a pasta docker/), clonado pela EC2 no boot."
  type        = string
}
