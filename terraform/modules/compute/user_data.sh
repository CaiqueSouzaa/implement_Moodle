#!/bin/bash
# TODO: (aluno) implemente o user_data da EC2:
#   1. instalar Docker e Docker Compose (dnf install docker / plugin compose)
#   2. clonar/copiar o conteúdo de docker/ (Dockerfile, docker-compose.yml, .env)
#   3. renderizar as variáveis ${db_host}, ${db_name}, ${db_user}, ${db_password}
#      via templatefile() no main.tf — nunca deixe senha literal neste arquivo
#   4. docker compose up -d
