# TODO: Após o apply, rode ./scripts/health-check.sh http://<ec2_public_dns>

output "ec2_public_dns" {
  description = "DNS público da EC2 (URL do Moodle)."
  value       = module.compute.ec2_public_dns
}

output "rds_endpoint" {
  description = "Endpoint do RDS (host:porta)."
  value       = module.database.rds_endpoint
}

output "vpc_id" {
  description = "ID da VPC."
  value       = module.networking.vpc_id
}
