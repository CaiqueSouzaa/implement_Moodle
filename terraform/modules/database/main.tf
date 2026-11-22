# -----------------------------------------------------------------------------
# Módulo database — stub do template
# Entrega obrigatória do aluno (ver CHALLENGE.md, seção "database").
# -----------------------------------------------------------------------------

# TODO: (aluno) provisione o RDS do Moodle. Requisitos:
#   - aws_db_subnet_group com as 2 subnets privadas (entrada: var.subnet_ids)
#   - aws_db_instance PostgreSQL 15, classe db.t3.micro, 20 GB
#   - publicly_accessible = false
#   - vpc_security_group_ids com o SG do RDS (entrada: var.security_group_id)
#   - username/password via var (nunca literal)
