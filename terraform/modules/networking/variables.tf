# TODO: Revise os valores padrão abaixo (CIDRs e AZs) antes do apply.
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
}

variable "availability_zones" {
  description = "Duas AZs distintas: a primeira recebe a subnet pública e a primeira privada; a segunda, a outra privada (exigência do aws_db_subnet_group)."
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "ssh_allowed_cidr" {
  description = "CIDR autorizado para acesso SSH à EC2. AVISO DE SEGURANÇA: o valor padrão 0.0.0.0/0 permite SSH de qualquer origem; restrinja ao seu próprio IP público (ex: 203.0.113.10/32)."
  type        = string
  default     = "0.0.0.0/0"
}
