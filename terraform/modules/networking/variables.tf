# TODO: (aluno) revise os defaults abaixo (CIDRs e AZs) antes do apply.
variable "project_name" {
  description = "Prefixo usado no nome e nas tags dos recursos de rede."
  type        = string
  default     = "moodle"
}

variable "vpc_cidr" {
  description = "Bloco CIDR da VPC."
  type        = string
  default     = "10.0.0.0/16"
}

variable "public_subnet_cidr" {
  description = "Bloco CIDR da subnet pública (EC2)."
  type        = string
  default     = "10.0.1.0/24"
}

variable "private_subnet_cidrs" {
  description = "Blocos CIDR das duas subnets privadas (RDS), na mesma ordem de availability_zones."
  type        = list(string)
  default     = ["10.0.2.0/24", "10.0.3.0/24"]

  validation {
    condition     = length(var.private_subnet_cidrs) == 2
    error_message = "Informe exatamente 2 CIDRs de subnets privadas."
  }
}

variable "availability_zones" {
  description = "Duas AZs distintas. A primeira hospeda a subnet pública e a primeira privada; a segunda hospeda a segunda privada (exigência do aws_db_subnet_group)."
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]

  validation {
    condition     = length(var.availability_zones) == 2 && length(distinct(var.availability_zones)) == 2
    error_message = "Informe exatamente 2 AZs distintas."
  }
}

variable "ssh_allowed_cidr" {
  # TODO: (aluno) restrinja ao seu IP antes do apply (ex.: 203.0.113.10/32);
  # o default 0.0.0.0/0 expõe a porta 22 para a Internet inteira.
  description = "CIDR autorizado para acesso SSH à EC2. AVISO DE SEGURANÇA: o valor padrão 0.0.0.0/0 permite SSH de qualquer origem; restrinja ao seu IP (ex.: 203.0.113.10/32)."
  type        = string
  default     = "0.0.0.0/0"

  validation {
    condition     = can(cidrhost(var.ssh_allowed_cidr, 0))
    error_message = "ssh_allowed_cidr deve ser um bloco CIDR válido, como 203.0.113.10/32."
  }
}
