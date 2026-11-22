#!/bin/bash
# -----------------------------------------------------------------------------
# user_data.sh — bootstrap da EC2 do Moodle (renderizado via templatefile)
#
# Passos: instala Docker + Compose v2, clona o fork com o stack Docker, gera o
# .env apontando para o RDS, escreve um compose de produção (sem serviço db —
# o banco é o RDS) e sobe o Moodle na porta 80.
#
# TODO: (aluno) revise a URL do fork e o mapeamento de portas conforme o seu
# ambiente antes do apply.
# -----------------------------------------------------------------------------
set -euxo pipefail

# 1. Docker Engine + plugin Compose v2 no Amazon Linux 2023
dnf -y update
dnf -y install docker git
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
systemctl enable --now docker
usermod -aG docker ec2-user

# 2. Código do stack (Dockerfile do Moodle) a partir do fork
rm -rf /opt/moodle
git clone --depth 1 "${repo_url}" /opt/moodle

# 3. .env de produção — conexão com o RDS (variáveis renderizadas pelo Terraform)
cat > /opt/moodle/docker/.env <<'ENVEOF'
MOODLE_DATABASE_HOST=${db_address}
MOODLE_DATABASE_PORT_NUMBER=${db_port}
MOODLE_DATABASE_NAME=${db_name}
MOODLE_DATABASE_USER=${db_username}
MOODLE_DATABASE_PASSWORD=${db_password}
MOODLE_USERNAME=${moodle_username}
MOODLE_PASSWORD=${moodle_password}
MOODLE_SITE_NAME=${moodle_site_name}
ENVEOF
chmod 600 /opt/moodle/docker/.env
chown ec2-user:ec2-user /opt/moodle/docker/.env

# 4. Compose de produção: apenas o serviço Moodle (banco = RDS, porta 80)
cat > /opt/moodle/docker/docker-compose.prod.yml <<'COMPOSEEOF'
services:
  moodle:
    build:
      context: .
      dockerfile: Dockerfile
    restart: unless-stopped
    ports:
      - "80:80"
    env_file:
      - .env
    environment:
      - MOODLE_DATABASE_TYPE=pgsql
    volumes:
      - moodle_data:/var/www/html
      - moodle_www:/var/moodledata

volumes:
  moodle_data:
  moodle_www:
COMPOSEEOF

# 5. Sobe o Moodle (build da imagem + start) e aguarda a resposta
cd /opt/moodle/docker
docker compose -f docker-compose.prod.yml -p moodle up -d --build

# Retentativas: o build pode demorar no primeiro boot
for i in $(seq 1 30); do
  if curl -fsS -o /dev/null "http://localhost/login/index.php"; then
    echo "Moodle respondendo em http://localhost/login/index.php"
    break
  fi
  sleep 10
done
