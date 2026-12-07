# TODO: (aluno) a região padrão é us-east-1; mude apenas se o Lab indicar outra.
provider "aws" {
  region = var.aws_region
}
