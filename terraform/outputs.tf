# TODO: (aluno) use ec2_public_dns para acessar o Moodle e rodar o health
# check pós-apply: ./scripts/health-check.sh http://<ec2_public_dns>

output "ec2_public_dns" {
  description = "DNS público da EC2 (URL do Moodle)."
  value       = module.compute.public_dns
}

output "rds_endpoint" {
  description = "Endpoint do RDS (host:porta)."
  value       = module.database.db_endpoint
}

output "vpc_id" {
  description = "ID da VPC provisionada."
  value       = module.networking.vpc_id
}

output "public_subnet_id" {
  description = "ID da subnet pública (EC2)."
  value       = module.networking.public_subnet_id
}

output "private_subnet_ids" {
  description = "IDs das subnets privadas (RDS)."
  value       = module.networking.private_subnet_ids
}
