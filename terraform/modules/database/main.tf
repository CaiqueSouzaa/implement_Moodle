# -----------------------------------------------------------------------------
# Subnet group do RDS
# -----------------------------------------------------------------------------
# O aws_db_subnet_group exige subnets em pelo menos 2 AZs distintas — por isso
# recebemos as duas subnets privadas criadas no módulo networking.

resource "aws_db_subnet_group" "this" {
  name       = "${var.project_name}-db-subnet-group"
  subnet_ids = var.subnet_ids

  tags = {
    Name = "${var.project_name}-db-subnet-group"
  }
}

# -----------------------------------------------------------------------------
# Instância RDS PostgreSQL
# -----------------------------------------------------------------------------
# TODO: (aluno) revise os defaults abaixo (classe, storage, versão) conforme o
# desenho do seu docs/architecture-design.md. Para o Learn Lab, db.t3.micro com
# 20 GB atende ao desafio e minimiza o consumo de crédito.

resource "aws_db_instance" "this" {
  identifier = "${var.project_name}-postgres"

  # Engine e versão compatíveis com o postgres:15 usado no ambiente Docker local
  engine         = "postgres"
  engine_version = var.engine_version

  # Classe e armazenamento exigidos pelo desafio
  instance_class        = var.instance_class
  allocated_storage     = var.allocated_storage
  storage_type          = "gp2"
  max_allocated_storage = 0

  # Credenciais — nunca literais; a senha chega como variável sensitive
  db_name  = var.db_name
  username = var.db_username
  password = var.db_password

  # Rede: subnets privadas, sem exposição pública
  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.security_group_id]
  publicly_accessible    = false
  multi_az               = false

  # Keep it cheap and disposable no Learn Lab
  backup_retention_period = 0
  skip_final_snapshot     = true
  deletion_protection     = false
  apply_immediately       = true

  # Desempenho suficiente para carga educacional
  auto_minor_version_upgrade = true

  tags = {
    Name = "${var.project_name}-postgres"
  }
}
