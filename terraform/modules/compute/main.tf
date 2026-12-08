# Instance profile do Learn Lab via data source: o Lab não permite criar
# recursos IAM. Na conta do Lab, o instance profile da role LabRole se chama
# LabInstanceProfile (com name = "LabRole" o data source falha: NoSuchEntity).
data "aws_iam_instance_profile" "lab_role" {
  name = "LabInstanceProfile"
}

# AMI Amazon Linux 2023 (x86_64) mais recente, publicada pela AWS
data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-x86_64"]
  }
}

resource "aws_key_pair" "moodle" {
  key_name   = "${var.project_name}-key"
  public_key = var.ec2_public_key
}

# TODO: Revise o tipo da instância e o tamanho do disco antes do apply.
resource "aws_instance" "moodle" {
  ami                    = data.aws_ami.al2023.id
  instance_type          = var.instance_type
  subnet_id              = var.public_subnet_id
  vpc_security_group_ids = [var.ec2_security_group]
  key_name               = aws_key_pair.moodle.key_name
  iam_instance_profile   = data.aws_iam_instance_profile.lab_role.name

  # Bootstrap: instala o Docker e sobe o Moodle apontando para o RDS
  user_data = templatefile("${path.module}/user_data.sh", {
    repo_url         = var.repo_url
    db_host          = split(":", var.rds_endpoint)[0]
    db_port          = split(":", var.rds_endpoint)[1]
    db_name          = var.db_name
    db_username      = var.db_username
    db_password      = var.db_password
    moodle_username  = var.moodle_username
    moodle_password  = var.moodle_password
    moodle_site_name = var.moodle_site_name
  })

  # 20 GB: o build da imagem do Moodle não cabe com folga nos 8 GB da AMI
  root_block_device {
    volume_type = "gp3"
    volume_size = 20
  }

  tags = {
    Name = "${var.project_name}-ec2"
  }
}
