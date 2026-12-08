# TODO: Estes outputs alimentam os módulos database e compute no main.tf raiz.
output "vpc_id" {
  description = "ID da VPC."
  value       = aws_vpc.this.id
}

output "public_subnet_id" {
  description = "ID da subnet pública (EC2)."
  value       = aws_subnet.public.id
}

output "private_subnet_ids" {
  description = "IDs das duas subnets privadas (subnet group do RDS)."
  value       = aws_subnet.private[*].id
}

output "ec2_security_group_id" {
  description = "ID do Security Group da EC2."
  value       = aws_security_group.ec2.id
}

output "rds_security_group_id" {
  description = "ID do Security Group do RDS."
  value       = aws_security_group.rds.id
}
