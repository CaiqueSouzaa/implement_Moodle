# TODO: (aluno) preencha as variáveis abaixo via TF_VAR_* ou terraform.tfvars (fora do git).
# Nunca versione credenciais; db_password, moodle_password e chaves são sensíveis.

# TODO: (aluno) preencha via TF_VAR_* ou terraform.tfvars (fora do git).
variable "aws_region" {
  description = "Região AWS do Learn Lab."
  type        = string
  default     = "us-east-1"
}

# TODO: (aluno) cole o conteúdo da chave pública OpenSSH (ssh-ed25519/rsa AAAA...).
variable "ec2_public_key" {
  description = "Conteúdo da chave pública OpenSSH (ssh-ed25519/rsa AAAA...)."
  type        = string
  sensitive   = true
}

# TODO: (aluno) informe o usuário do RDS via TF_VAR_db_username.
variable "db_username" {
  description = "Usuário do RDS. Informe via TF_VAR_db_username."
  type        = string
  sensitive   = true
}

# TODO: (aluno) informe a senha do RDS via TF_VAR_db_password (mín. 8 caracteres).
variable "db_password" {
  description = "Senha do RDS (mín. 8 caracteres). Informe via TF_VAR_db_password."
  type        = string
  sensitive   = true
}

# TODO: (aluno) restrinja ao SEU IP em notação /32 (ex.: 203.0.113.10/32); nunca 0.0.0.0/0.
variable "ssh_allowed_cidr" {
  description = "CIDR autorizado para SSH (IP do aluno, ex.: 203.0.113.10/32)."
  type        = string

  validation {
    condition     = can(cidrhost(var.ssh_allowed_cidr, 0)) && var.ssh_allowed_cidr != "0.0.0.0/0"
    error_message = "ssh_allowed_cidr deve ser um CIDR válido em /32 (ex.: 203.0.113.10/32) e nunca 0.0.0.0/0."
  }
}

# TODO: (aluno) informe a senha do administrador do Moodle via TF_VAR_moodle_password.
variable "moodle_password" {
  description = "Senha do administrador do Moodle. Informe via TF_VAR_moodle_password."
  type        = string
  sensitive   = true
}

# TODO: (aluno) informe a URL HTTPS do seu fork (repo com docker/).
variable "repo_url" {
  description = "URL HTTPS do fork com o docker/ a ser clonado pela EC2."
  type        = string
}

# TODO: (aluno) branch do fork a ser clonada pela EC2 (default "main").
# Use um branch de correção só para testá-lo na AWS antes do merge
# (-var 'repo_branch=fix/...'); depois do merge, volte para "main". Trocar o
# valor recria a EC2 (user_data_replace_on_change); o RDS não é afetado.
variable "repo_branch" {
  description = "Branch do fork clonada no bootstrap da EC2 (ex.: main, fix/entrega-final)."
  type        = string
  default     = "main"

  validation {
    condition     = var.repo_branch != ""
    error_message = "repo_branch nao pode ser vazio — informe um branch valido do fork."
  }
}
