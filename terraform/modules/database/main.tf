# Subnet group do RDS: as duas subnets privadas, em AZs distintas (exigência
# do aws_db_subnet_group).
resource "aws_db_subnet_group" "moodle" {
  name       = "${var.project_name}-db-subnet-group"
  subnet_ids = var.private_subnet_ids

  tags = {
    Name = "${var.project_name}-db-subnet-group"
  }
}

# TODO: Revise classe, armazenamento e versão do RDS conforme o
# docs/architecture-design.md antes do apply.
resource "aws_db_instance" "moodle" {
  identifier        = "${var.project_name}-postgres"
  engine            = "postgres"
  engine_version    = "15"
  instance_class    = "db.t3.micro"
  allocated_storage = 20
  storage_type      = "gp2"

  # Credenciais via variáveis sensitive, nunca literais
  db_name  = var.db_name
  username = var.db_username
  password = var.db_password

  # Só nas subnets privadas, sem acesso público
  db_subnet_group_name   = aws_db_subnet_group.moodle.name
  vpc_security_group_ids = [var.rds_security_group]
  publicly_accessible    = false
  multi_az               = false

  # Ambiente descartável do Learn Lab: sem backup automático e sem snapshot
  # final, para o terraform destroy terminar sem passo manual
  backup_retention_period = 0
  skip_final_snapshot     = true

  tags = {
    Name = "${var.project_name}-postgres"
  }
}
