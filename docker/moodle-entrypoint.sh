#!/bin/bash
# =============================================================================
# moodle-entrypoint.sh — Entrypoint do contêiner Moodle 4.1
#
# Usa as variáveis MOODLE_DATABASE_* e MOODLE_* do docker-compose.yml para:
#   1. esperar o PostgreSQL aceitar conexões;
#   2. gerar /var/www/html/config.php a cada start;
#   3. instalar o banco pela CLI do Moodle na primeira execução;
#   4. repassar o controle ao entrypoint oficial do PHP (Apache).
# Assim o Moodle sobe instalado, sem o instalador web manual — local (serviço
# db) e na EC2 (RDS).
#
# TODO: Ajuste o idioma (--lang) da instalação conforme o seu ambiente.
# =============================================================================
set -euo pipefail

# Senhas sem valor padrão: sem elas o contêiner para com erro claro.
: "${MOODLE_DATABASE_PASSWORD:?defina MOODLE_DATABASE_PASSWORD no .env}"
: "${MOODLE_PASSWORD:?defina MOODLE_PASSWORD no .env}"

DB_HOST="${MOODLE_DATABASE_HOST:-db}"
DB_PORT="${MOODLE_DATABASE_PORT_NUMBER:-5432}"
DB_NAME="${MOODLE_DATABASE_NAME:-moodle}"
DB_USER="${MOODLE_DATABASE_USER:-moodle}"
DB_PASS="${MOODLE_DATABASE_PASSWORD}"
WWWROOT="${MOODLE_WWWROOT:-http://localhost:8080}"

# Escapa um valor para string PHP entre aspas simples (\ e ' viram \\ e \').
php_quote() {
    local value="$1" bs='\' q="'"
    value="${value//"$bs"/"$bs$bs"}"
    value="${value//"$q"/"$bs$q"}"
    printf '%s' "$value"
}

# Testa a conexão com o banco via PDO. Sai com 0 se a tabela mdl_config
# existe (Moodle instalado), 1 se não existe e 2 se não conectou.
db_state() {
    php -r '
        try {
            $pdo = new PDO(
                sprintf("pgsql:host=%s;port=%d;dbname=%s", $argv[1], (int) $argv[2], $argv[3]),
                $argv[4], $argv[5], [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]
            );
        } catch (Throwable $e) {
            exit(2);
        }
        $found = (int) $pdo->query(
            "SELECT CASE WHEN to_regclass(\x27mdl_config\x27) IS NULL THEN 0 ELSE 1 END"
        )->fetchColumn();
        exit($found === 1 ? 0 : 1);
    ' "$DB_HOST" "$DB_PORT" "$DB_NAME" "$DB_USER" "$DB_PASS"
}

# 1. Espera o PostgreSQL (até 10 min: 120 tentativas x 5 s)
echo "[entrypoint] Aguardando PostgreSQL em ${DB_HOST}:${DB_PORT} ..."
state=2
for _ in $(seq 1 120); do
    state=0
    db_state || state=$?
    [ "$state" -ne 2 ] && break
    sleep 5
done
if [ "$state" -eq 2 ]; then
    echo "[entrypoint] ERRO: PostgreSQL não respondeu em ${DB_HOST}:${DB_PORT}." >&2
    exit 1
fi

# 2. Gera o config.php (dbtype pgsql, dataroot fora do DocumentRoot)
cat > /var/www/html/config.php <<PHPEOF
<?php
unset(\$CFG);
global \$CFG;
\$CFG = new stdClass();

\$CFG->dbtype    = 'pgsql';
\$CFG->dblibrary = 'native';
\$CFG->dbhost    = '$(php_quote "$DB_HOST")';
\$CFG->dbname    = '$(php_quote "$DB_NAME")';
\$CFG->dbuser    = '$(php_quote "$DB_USER")';
\$CFG->dbpass    = '$(php_quote "$DB_PASS")';
\$CFG->prefix    = 'mdl_';
\$CFG->dboptions = array('dbport' => '$(php_quote "$DB_PORT")');

\$CFG->wwwroot   = '$(php_quote "$WWWROOT")';
\$CFG->dataroot  = '/var/moodledata';
\$CFG->admin     = 'admin';
\$CFG->directorypermissions = 0770;

require_once(__DIR__ . '/lib/setup.php');
PHPEOF
chown www-data:www-data /var/www/html/config.php
chmod 0640 /var/www/html/config.php

# 3. Instala o banco na primeira execução (tabela mdl_config ausente)
if [ "$state" -eq 1 ]; then
    echo "[entrypoint] Instalando o banco do Moodle ..."
    cd /var/www/html
    runuser -u www-data -- php admin/cli/install_database.php \
        --agree-license \
        --lang=en \
        --adminuser="${MOODLE_USERNAME:-admin}" \
        --adminpass="$MOODLE_PASSWORD" \
        --fullname="${MOODLE_SITE_NAME:-Moodle}" \
        --shortname=moodle
else
    echo "[entrypoint] Banco já instalado."
fi

# 4. Apache em primeiro plano (CMD apache2-foreground)
exec docker-php-entrypoint "$@"
