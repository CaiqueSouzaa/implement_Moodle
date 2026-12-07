# TODO: (aluno) use public_dns na validação do deploy:
# ./scripts/health-check.sh http://<public_dns> (critério 6 da rubrica).
output "instance_id" {
  description = "ID da instância EC2 do Moodle."
  value       = aws_instance.moodle.id
}

output "public_ip" {
  description = "IP público (IPv4) da instância."
  value       = aws_instance.moodle.public_ip
}

output "public_dns" {
  description = "DNS público da instância — URL usada para acessar o Moodle e rodar o health-check."
  value       = aws_instance.moodle.public_dns
}

output "ssh_key_name" {
  description = "Nome do key pair criado para acesso SSH à instância."
  value       = aws_key_pair.this.key_name
}
