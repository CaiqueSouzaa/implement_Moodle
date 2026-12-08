# TODO: Revise o CIDR da VPC e das subnets conforme o docs/architecture-design.md.

# -----------------------------------------------------------------------------
# VPC (DNS hostnames habilitado para a EC2 receber o DNS público)
# -----------------------------------------------------------------------------
resource "aws_vpc" "this" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true

  tags = {
    Name = "${var.project_name}-vpc"
  }
}

# -----------------------------------------------------------------------------
# Subnets
# -----------------------------------------------------------------------------

# Subnet pública: hospeda a EC2 do Moodle
resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.this.id
  cidr_block              = var.public_subnet_cidr
  availability_zone       = var.availability_zones[0]
  map_public_ip_on_launch = true

  tags = {
    Name = "${var.project_name}-public-subnet"
  }
}

# Subnets privadas: hospedam o RDS. O aws_db_subnet_group exige 2 AZs distintas.
# Sem associação explícita, usam a route table principal da VPC (só rota local).
resource "aws_subnet" "private" {
  count = 2

  vpc_id            = aws_vpc.this.id
  cidr_block        = var.private_subnet_cidrs[count.index]
  availability_zone = var.availability_zones[count.index]

  tags = {
    Name = "${var.project_name}-private-subnet-${count.index + 1}"
  }
}

# -----------------------------------------------------------------------------
# Internet Gateway e route table pública
# -----------------------------------------------------------------------------

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id

  tags = {
    Name = "${var.project_name}-igw"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }

  tags = {
    Name = "${var.project_name}-public-rt"
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# -----------------------------------------------------------------------------
# Security Groups
# (a AWS só aceita ASCII na description de SGs e regras: sem acentos)
# -----------------------------------------------------------------------------

# SG da EC2: HTTP aberto e SSH restrito ao CIDR informado
resource "aws_security_group" "ec2" {
  name        = "${var.project_name}-ec2-sg"
  description = "Moodle EC2: HTTP publico e SSH restrito"
  vpc_id      = aws_vpc.this.id

  ingress {
    description = "HTTP publico (Moodle)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "SSH restrito ao CIDR informado"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.ssh_allowed_cidr]
  }

  egress {
    description = "Saida irrestrita"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-ec2-sg"
  }
}

# SG do RDS: PostgreSQL apenas a partir do SG da EC2
resource "aws_security_group" "rds" {
  name        = "${var.project_name}-rds-sg"
  description = "Moodle RDS: PostgreSQL apenas a partir do SG da EC2"
  vpc_id      = aws_vpc.this.id

  ingress {
    description     = "PostgreSQL a partir do SG da EC2"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.ec2.id]
  }

  tags = {
    Name = "${var.project_name}-rds-sg"
  }
}
