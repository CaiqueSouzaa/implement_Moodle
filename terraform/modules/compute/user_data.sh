#!/bin/bash
# -----------------------------------------------------------------------------
# user_data.sh — bootstrap da EC2 (renderizado pelo templatefile() do módulo
# compute). Instala o Docker e o Docker Compose v2, clona o fork com a pasta
# docker/, cria o .env apontando para o RDS e sobe o Moodle na porta 80.
#
# TODO: Confirme que o repo_url do terraform.tfvars aponta para o seu fork.
#
# O templatefile() substitui as variáveis do Terraform; as do bash levam o
# cifrão dobrado para escapar.
# -----------------------------------------------------------------------------
set -euo pipefail

# 1. Docker Engine (repositório do Amazon Linux 2023) e git
dnf -y install docker git

# 2. Docker Compose v2 como plugin do Docker, com o buildx que o
#    `docker compose build` exige (0.17+; o Docker do dnf não traz o buildx)
PLUGINS=/usr/local/lib/docker/cli-plugins
mkdir -p "$${PLUGINS}"
curl -fsSL -o "$${PLUGINS}/docker-compose" \
  https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-linux-x86_64
curl -fsSL -o "$${PLUGINS}/docker-buildx" \
  https://github.com/docker/buildx/releases/download/v0.17.0/buildx-v0.17.0.linux-amd64
chmod +x "$${PLUGINS}/docker-compose" "$${PLUGINS}/docker-buildx"

# 3. Serviço do Docker
systemctl enable --now docker

# 4. Arquivos Docker do fork em /opt/moodle
git clone --depth 1 "${repo_url}" /opt/moodle
cd /opt/moodle/docker

# 5. .env com as variáveis do RDS (valores renderizados pelo Terraform)
cat > .env <<'ENVEOF'
MOODLE_DATABASE_HOST=${db_host}
MOODLE_DATABASE_PORT_NUMBER=${db_port}
MOODLE_DATABASE_NAME=${db_name}
MOODLE_DATABASE_USER=${db_username}
MOODLE_DATABASE_PASSWORD=${db_password}
MOODLE_USERNAME=${moodle_username}
MOODLE_PASSWORD=${moodle_password}
MOODLE_SITE_NAME=${moodle_site_name}
ENVEOF

# O Moodle redireciona todo acesso para o wwwroot, então ele precisa ser o
# DNS público da instância (lido do metadata service, IMDSv2)
TOKEN=$(curl -fsS -X PUT http://169.254.169.254/latest/api/token \
  -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
PUBLIC_DNS=$(curl -fsS -H "X-aws-ec2-metadata-token: $${TOKEN}" \
  http://169.254.169.254/latest/meta-data/public-hostname)
echo "MOODLE_WWWROOT=http://$${PUBLIC_DNS}" >> .env
chmod 600 .env

# 6. Compose da EC2: só o Moodle (o banco é o RDS), na porta 80
cat > docker-compose.prod.yml <<'COMPOSEEOF'
services:
  moodle:
    build: .
    restart: unless-stopped
    ports:
      - "80:80"
    env_file:
      - .env
    volumes:
      - moodledata:/var/moodledata

volumes:
  moodledata:
COMPOSEEOF

docker compose -f docker-compose.prod.yml up -d --build
