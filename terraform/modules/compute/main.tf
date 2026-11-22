# -----------------------------------------------------------------------------
# Módulo compute — stub do template
# Entrega obrigatória do aluno (ver CHALLENGE.md, seção "compute").
# -----------------------------------------------------------------------------

# TODO: (aluno) instancie a EC2 do Moodle. Requisitos:
#   - aws_instance com AMI Amazon Linux 2023 e tipo t3.medium
#   - subnet pública (entrada: var.subnet_id) com IP público
#   - Security Group da EC2 (entrada: var.security_group_id)
#   - IAM instance profile via DATA SOURCE do role "LabRole"
#     (não crie aws_iam_role — o Learn Lab não permite)
#   - aws_key_pair a partir de var.public_key_path
#   - user_data gerado com templatefile("${path.module}/user_data.sh", {...})
