# TODO: Use o ec2_public_dns no health check: ./scripts/health-check.sh http://<dns>
output "ec2_public_dns" {
  description = "DNS público da EC2 (URL do Moodle)."
  value       = aws_instance.moodle.public_dns
}

output "ec2_instance_id" {
  description = "ID da instância EC2."
  value       = aws_instance.moodle.id
}
