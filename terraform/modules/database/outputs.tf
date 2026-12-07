# TODO: (aluno) consuma db_endpoint no módulo compute (user_data) para
# apontar o MOODLE_DATABASE_HOST do compose para o RDS em vez do "db" local.
output "db_endpoint" {
  description = "Endpoint completo do RDS (host:porta), ex.: moodle-postgres.xxxx.us-east-1.rds.amazonaws.com:5432"
  value       = aws_db_instance.this.endpoint
}

output "db_address" {
  description = "Endereço (host) do RDS, sem a porta. É o valor para MOODLE_DATABASE_HOST."
  value       = aws_db_instance.this.address
}

output "db_port" {
  description = "Porta do RDS (5432)."
  value       = aws_db_instance.this.port
}

output "db_name" {
  description = "Nome do banco de dados criado no RDS."
  value       = aws_db_instance.this.db_name
}

output "db_username" {
  description = "Usuário de acesso ao banco (sensível, como a variável de origem; a senha nunca é exposta)."
  value       = aws_db_instance.this.username
  sensitive   = true
}
