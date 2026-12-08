# TODO: O rds_endpoint alimenta o módulo compute (MOODLE_DATABASE_HOST do .env).
output "rds_endpoint" {
  description = "Endpoint do RDS (host:porta)."
  value       = aws_db_instance.moodle.endpoint
}

output "rds_port" {
  description = "Porta do RDS (5432)."
  value       = aws_db_instance.moodle.port
}
