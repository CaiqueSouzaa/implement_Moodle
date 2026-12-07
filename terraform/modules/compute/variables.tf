# TODO: (aluno) informe os valores obrigatórios via terraform.tfvars (fora do
# git) — conteúdo da chave pública, senha do banco e senha do admin.
variable "project_name" {
  description = "Prefixo usado no nome e nas tags dos recursos de compute."
  type        = string
  default     = "moodle"
}

variable "subnet_id" {
  description = "ID da subnet pública onde a EC2 será criada (saída do módulo networking)."
  type        = string
}

variable "security_group_id" {
  description = "ID do Security Group da EC2 (saída do módulo networking)."
  type        = string
}

variable "instance_type" {
  description = "Tipo da instância EC2. O desafio exige t3.medium."
  type        = string
  default     = "t3.medium"
}

variable "root_volume_size" {
  description = "Tamanho do volume raiz da EC2, em GB."
  type        = number
  default     = 20
}

variable "iam_instance_profile_name" {
  description = "Nome do instance profile pré-existente do Learn Lab. Não crie recursos IAM."
  type        = string
  default     = "LabInstanceProfile"
}

# --- Critério 9.3: chave pública como conteúdo, sensitive, sem default -------
variable "ec2_public_key" {
  description = "Conteúdo da chave pública no formato OpenSSH (ex: ssh-rsa AAAA...). Usada para criar o recurso aws_key_pair."
  type        = string
  sensitive   = true
}

# --- Conexão com o RDS (saídas do módulo database) ---------------------------
variable "db_address" {
  description = "Host do RDS (saída db_address do módulo database)."
  type        = string
}

variable "db_port" {
  description = "Porta do RDS (saída db_port do módulo database)."
  type        = number
  default     = 5432
}

variable "db_name" {
  description = "Nome do banco no RDS (saída db_name do módulo database)."
  type        = string
}

variable "db_username" {
  description = "Usuário do banco no RDS (saída db_username do módulo database)."
  type        = string
  sensitive   = true
}

variable "db_password" {
  description = "Senha do banco RDS (mesma informada ao módulo database)."
  type        = string
  sensitive   = true
}

# --- Credenciais do admin do Moodle ------------------------------------------
variable "moodle_username" {
  description = "Usuário administrador do Moodle (MOODLE_USERNAME no compose)."
  type        = string
  default     = "admin"
}

variable "moodle_password" {
  description = "Senha do administrador do Moodle (MOODLE_PASSWORD no compose)."
  type        = string
  sensitive   = true
}

variable "moodle_site_name" {
  description = "Nome exibido no site Moodle (MOODLE_SITE_NAME no compose)."
  type        = string
  default     = "Moodle Challenge"
}

# --- Código-fonte do stack Docker --------------------------------------------
variable "repo_url" {
  description = "URL HTTPS do repositório (fork) com docker/Dockerfile a ser clonado pela EC2. Ex.: https://github.com/SEU_USUARIO/implement_Moodle.git"
  type        = string
}

variable "repo_branch" {
  description = "Branch do repositório clonada no bootstrap (git clone -b). Default \"main\"."
  type        = string
  default     = "main"

  validation {
    condition     = var.repo_branch != ""
    error_message = "repo_branch nao pode ser vazio — informe um branch valido do fork."
  }
}
