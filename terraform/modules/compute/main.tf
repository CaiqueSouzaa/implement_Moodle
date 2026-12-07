# -----------------------------------------------------------------------------
# LabInstanceProfile (role LabRole) via data source — o Learn Lab não permite criar roles/policies IAM,
# então apenas referenciamos o instance profile pré-existente.
# -----------------------------------------------------------------------------

data "aws_iam_instance_profile" "lab" {
  name = var.iam_instance_profile_name
}

# -----------------------------------------------------------------------------
# AMI Amazon Linux 2023 (x86_64, HVM) — mantida pela AWS, Docker via dnf
# -----------------------------------------------------------------------------

data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-x86_64"]
  }

  filter {
    name   = "architecture"
    values = ["x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

# -----------------------------------------------------------------------------
# Key pair — conteúdo da chave pública OpenSSH chega via variável sensitive
# (critério 9.3), nunca hardcoded.
# -----------------------------------------------------------------------------

resource "aws_key_pair" "this" {
  key_name   = "${var.project_name}-key"
  public_key = var.ec2_public_key
}

# -----------------------------------------------------------------------------
# Instância EC2 do Moodle
# -----------------------------------------------------------------------------
# TODO: (aluno) revise o tipo da instância e o tamanho do volume raiz antes do
# apply; t3.medium com 20 GB atende ao desafio no Learn Lab.

resource "aws_instance" "moodle" {
  ami                         = data.aws_ami.al2023.id
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [var.security_group_id]
  key_name                    = aws_key_pair.this.key_name
  associate_public_ip_address = true

  # Instance profile pré-existente (LabInstanceProfile, role LabRole), referenciado sem criar IAM
  iam_instance_profile = data.aws_iam_instance_profile.lab.name

  # Bootstrap: instala Docker, clona o repo e sobe o Moodle apontando para o RDS
  user_data = templatefile("${path.module}/user_data.sh", {
    repo_url         = var.repo_url
    repo_branch      = var.repo_branch
    db_address       = var.db_address
    db_port          = var.db_port
    db_name          = var.db_name
    db_username      = var.db_username
    db_password      = var.db_password
    moodle_username  = var.moodle_username
    moodle_password  = var.moodle_password
    moodle_site_name = var.moodle_site_name
  })
  user_data_replace_on_change = true

  root_block_device {
    volume_type = "gp3"
    volume_size = var.root_volume_size
    encrypted   = false
  }

  tags = {
    Name = "${var.project_name}-ec2"
  }
}
