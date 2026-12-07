#!/bin/bash
# -----------------------------------------------------------------------------
# user_data.sh — bootstrap da EC2 do Moodle (renderizado via templatefile)
#
# Passos: instala Docker + Compose v2, clona o fork com o stack Docker, gera o
# .env apontando para o RDS, escreve um compose de produção (sem serviço db —
# o banco é o RDS) e sobe o Moodle na porta 80.
#
# TODO:
# (aluno) revise a URL do fork e o mapeamento de portas conforme o seu
# ambiente antes do apply.
# -----------------------------------------------------------------------------
set -euxo pipefail

# Versões fixas (não-flutuantes) das ferramentas de build (AC 2.2 / Bug 1.2).
# NOTA: escape $$ porque o script é renderizado via templatefile().
COMPOSE_VERSION="v2.32.4"
BUILDX_VERSION="v0.17.0"

# 1. Docker Engine + plugin Compose v2 no Amazon Linux 2023
dnf -y update
dnf -y install docker git
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL "https://github.com/docker/compose/releases/download/$${COMPOSE_VERSION}/docker-compose-linux-x86_64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

# buildx >= 0.17 é exigido pelo `docker compose build` (Bug Condition 1.2).
# Valida a existência da release antes de baixar o asset linux-amd64.
BUILDX_ASSET="buildx-$${BUILDX_VERSION}.linux-amd64"
BUILDX_URL="https://github.com/docker/buildx/releases/download/$${BUILDX_VERSION}/$${BUILDX_ASSET}"
if curl -fsI "$${BUILDX_URL}" >/dev/null; then
  mkdir -p /usr/local/lib/docker/cli-plugins
  curl -fsSL "$${BUILDX_URL}" -o /usr/local/lib/docker/cli-plugins/docker-buildx
  chmod +x /usr/local/lib/docker/cli-plugins/docker-buildx
else
  echo "ERRO: release de buildx $${BUILDX_VERSION} não encontrada em $${BUILDX_URL}" >&2
  exit 1
fi

systemctl enable --now docker
usermod -aG docker ec2-user

# 2. Código do stack (Dockerfile do Moodle) a partir do fork
rm -rf /opt/moodle
git clone --depth 1 -b "${repo_branch}" "${repo_url}" /opt/moodle

# 3. DNS público via IMDSv2 — necessário para o MOODLE_WWWROOT (AC 2.4 / Bug 1.4).
# NOTA: escape $$ — o script é renderizado via templatefile().
TOKEN=$(curl -fsS -X PUT "http://169.254.169.254/latest/api/token" \
  -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
PUBLIC_HOSTNAME=$(curl -fsSH "X-aws-ec2-metadata-token: $${TOKEN}" \
  "http://169.254.169.254/latest/meta-data/public-hostname" || true)

# Fallback: hostname vazio → usa o IP público (com aviso no log).
if [ -z "$${PUBLIC_HOSTNAME}" ]; then
  echo "AVISO: public-hostname vazio via IMDSv2; usando public-ipv4" >&2
  PUBLIC_IPV4=$(curl -fsSH "X-aws-ec2-metadata-token: $${TOKEN}" \
    "http://169.254.169.254/latest/meta-data/public-ipv4" || true)
  if [ -z "$${PUBLIC_IPV4}" ]; then
    echo "ERRO: nao foi possivel obter hostname nem IP publico via IMDSv2" >&2
    exit 1
  fi
  PUBLIC_HOSTNAME="$${PUBLIC_IPV4}"
fi
echo "MOODLE_WWWROOT sera http://$${PUBLIC_HOSTNAME}"

# 4. .env de produção — conexão com o RDS (variáveis renderizadas pelo Terraform)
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

# MOODLE_WWWROOT via DNS público obtido no IMDSv2 (heredoc acima é quoted,
# logo a variável bash precisa ser expandida fora dele).
echo "MOODLE_WWWROOT=http://$${PUBLIC_HOSTNAME}" >> /opt/moodle/docker/.env
chmod 600 /opt/moodle/docker/.env
chown ec2-user:ec2-user /opt/moodle/docker/.env

# 5. Compose de produção: apenas o serviço Moodle (banco = RDS, porta 80).
# O codigo do Moodle fica na IMAGEM (Bug 2.8): nenhum volume nomeado em
# /var/www/html — apenas o dataroot /var/moodledata. env_file no formato
# lista com required:false (Bug 2.9) e MOODLE_WWWROOT interpolado do .env
# no formato puro dolar-chave NOME (AC 3.3). NOTA: escape $$ — templatefile().
cat > /opt/moodle/docker/docker-compose.prod.yml <<'COMPOSEEOF'
# TODO: (aluno) revise portas e limites de recursos antes do uso real.
services:
  moodle:
    build:
      context: .
      dockerfile: Dockerfile
    restart: unless-stopped
    ports:
      - "80:80"
    env_file:
      - path: .env
        required: false
    environment:
      - MOODLE_DATABASE_TYPE=pgsql
      - MOODLE_WWWROOT=$${MOODLE_WWWROOT}
    volumes:
      - moodledata:/var/moodledata

volumes:
  moodledata:
COMPOSEEOF

# 6. Sobe o Moodle (build da imagem + start) e aguarda a resposta
cd /opt/moodle/docker
docker compose -f docker-compose.prod.yml -p moodle up -d --build

# Espera ativa: até 20 min (120 iteracoes x 10s) pela pagina de login REAL
# (formulario com name="username") — Bug Condition 1.5 / AC 2.5.
# NOTA: escape $$ — o script e renderizado via templatefile().
# O pedido vai para localhost, mas com Host igual ao do MOODLE_WWWROOT: com
# Host: localhost o Moodle responde 303 para o wwwroot e o formulario nunca
# aparece (o laco esgotaria os 20 min com o Moodle no ar).
# O corpo vai para um arquivo antes do grep: com pipefail, `curl | grep -q`
# falha com o login no ar, porque o grep sai no primeiro acerto e o curl
# recebe SIGPIPE ("Failed writing body", codigo 23).
HEALTH_URL="http://localhost/login/index.php"
MOODLE_READY=0
for i in $(seq 1 120); do
  # --max-time evita que um curl travado bloqueie a iteracao
  if curl -fsS --max-time 8 -H "Host: $${PUBLIC_HOSTNAME}" -o /tmp/moodle-login.html "$${HEALTH_URL}" &&
     grep -q 'name="username"' /tmp/moodle-login.html; then
    echo "Moodle instalado e respondendo em $${HEALTH_URL} (tentativa $${i})"
    MOODLE_READY=1
    break
  fi
  echo "Aguardando Moodle ($${i}/120)..."
  sleep 10
done

if [ "$${MOODLE_READY}" -ne 1 ]; then
  echo "============================================================" >&2
  echo "ERRO: Moodle NAO respondeu em $${HEALTH_URL} apos 20 min." >&2
  echo "Diagnostico — status dos containers:" >&2
  docker compose -f docker-compose.prod.yml -p moodle ps >&2 || true
  echo "Diagnostico — ultimas 20 linhas de log:" >&2
  docker compose -f docker-compose.prod.yml -p moodle logs --tail=20 >&2 || true
  echo "Consulte /var/log/cloud-init-output.log na instancia" >&2
  echo "(ou 'Get system log' no console da AWS)." >&2
  echo "============================================================" >&2
  exit 1
fi
