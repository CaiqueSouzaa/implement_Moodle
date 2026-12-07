#!/bin/bash
# =============================================================================
# moodle-entrypoint.sh — Entrypoint do contêiner Moodle 4.1
# =============================================================================
# Responsabilidades (Correção 2 — Instalação automática, AC 2.6):
#   1. Esperar o PostgreSQL aceitar conexões (loop com timeout)
#   2. Gerar /var/www/html/config.php a CADA start a partir de
#      MOODLE_DATABASE_* e MOODLE_WWWROOT
#   3. Checar a tabela mdl_config (PDO) para detectar instalação
#   4. Se ausente, instalar o banco via admin/cli/install_database.php
#   5. Repassar o controle ao docker-php-entrypoint (apache2-foreground)
# =============================================================================
# TODO: Ajuste timeouts, defaults e idioma conforme o seu ambiente.
# =============================================================================

set -euo pipefail

# -----------------------------------------------------------------------------
# Defaults e variáveis de ambiente
# -----------------------------------------------------------------------------
# Senhas são OBRIGATÓRIAS e nunca têm valor padrão literal (AC 3.8 — nenhuma
# credencial em texto literal em arquivo versionado). Sem elas o contêiner
# encerra com erro claro, em vez de subir com uma senha conhecida.
: "${MOODLE_DATABASE_PASSWORD:?defina MOODLE_DATABASE_PASSWORD no .env (copie docker/.env.example para docker/.env)}"
: "${MOODLE_PASSWORD:?defina MOODLE_PASSWORD no .env (senha do administrador do Moodle)}"

DB_HOST="${MOODLE_DATABASE_HOST:-db}"
DB_PORT="${MOODLE_DATABASE_PORT:-${MOODLE_DATABASE_PORT_NUMBER:-5432}}"
DB_NAME="${MOODLE_DATABASE_NAME:-moodle}"
DB_USER="${MOODLE_DATABASE_USER:-moodle}"
DB_PASS="${MOODLE_DATABASE_PASSWORD}"

MOODLE_WWWROOT="${MOODLE_WWWROOT:-http://localhost:8080}"
MOODLE_USERNAME="${MOODLE_USERNAME:-admin}"
MOODLE_SITE_NAME="${MOODLE_SITE_NAME:-Moodle Site}"
MOODLE_ADMIN_EMAIL="${MOODLE_ADMIN_EMAIL:-admin@example.com}"

# Escapa um valor para string PHP entre aspas simples (\ e ' viram \\ e \').
php_quote() {
    local value="$1" bs='\' q="'"
    value="${value//"$bs"/"$bs$bs"}"
    value="${value//"$q"/"$bs$q"}"
    printf '%s' "$value"
}

MOODLE_DATAROOT="/var/moodledata"
MOODLE_WWWDIR="/var/www/html"

# -----------------------------------------------------------------------------
# 1. Esperar o PostgreSQL aceitar conexões
#    (loop de até 120 tentativas x 5s = 10 min; pdo_pgsql via php -r)
# -----------------------------------------------------------------------------
echo "[entrypoint] Aguardando PostgreSQL em ${DB_HOST}:${DB_PORT} ..."

wait_for_db() {
    local max_tries=120
    local i=0
    while [ "$i" -lt "$max_tries" ]; do
        i=$((i + 1))
        # Preferir utilitários nativos quando disponíveis na imagem
        if command -v pg_isready >/dev/null 2>&1; then
            if pg_isready -q -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME"; then
                return 0
            fi
        elif command -v nc >/dev/null 2>&1; then
            if nc -z "$DB_HOST" "$DB_PORT" 2>/dev/null; then
                return 0
            fi
        else
            # Fallback universal: PDO via php -r (pdo_pgsql está na imagem)
            if php -r '
                try {
                    $pdo = new PDO(
                        sprintf("pgsql:host=%s;port=%d;dbname=%s", $argv[1], (int)$argv[2], $argv[3]),
                        $argv[4], $argv[5],
                        [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]
                    );
                    exit(0);
                } catch (Throwable $e) {
                    exit(1);
                }
            ' "$DB_HOST" "$DB_PORT" "$DB_NAME" "$DB_USER" "$DB_PASS" 2>/dev/null; then
                return 0
            fi
        fi
        sleep 5
    done
    return 1
}

if ! wait_for_db; then
    echo "[entrypoint] ERRO: PostgreSQL nao respondeu em ${DB_HOST}:${DB_PORT} apos 10 minutos." >&2
    exit 1
fi
echo "[entrypoint] PostgreSQL disponivel."

# -----------------------------------------------------------------------------
# 2. Gerar /var/www/html/config.php a CADA start (idempotente)
#    Escrever como root e depois ajustar dono para www-data (Apache)
# -----------------------------------------------------------------------------
echo "[entrypoint] Gerando ${MOODLE_WWWDIR}/config.php (wwwroot=${MOODLE_WWWROOT}) ..."

cat > "${MOODLE_WWWDIR}/config.php" <<PHPEOF
<?php
// Moodle 4.1 configuration file — gerado pelo entrypoint a cada start.
// TODO: Parametros avancados (memcache, reverse proxy) devem ser ajustados aqui.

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
\$CFG->dboptions = array(
    'dbpersist'   => 0,
    'dbport'      => '$(php_quote "$DB_PORT")',
    'dbsocket'    => false,
);

\$CFG->wwwroot   = '$(php_quote "$MOODLE_WWWROOT")';
\$CFG->dataroot  = '${MOODLE_DATAROOT}';

// Diretorio de aplicativos e cache
\$CFG->admin     = 'admin';
\$CFG->directorypermissions = 0770;

// Desativar depuracao em producao
\$CFG->debug     = (E_ALL & ~E_DEPRECATED);
\$CFG->debugdisplay = 0;

date_default_timezone_set('America/Sao_Paulo');
@ini_set('display_errors', '0');
@ini_set('log_errors', '1');

if (is_readable(__DIR__ . '/lib/setup.php')) {
    require_once(__DIR__ . '/lib/setup.php');
} else {
    // Alguma coisa esta muito errada na instalacao
    trigger_error('Arquivo lib/setup.php nao encontrado!', E_USER_ERROR);
}
PHPEOF

chown www-data:www-data "${MOODLE_WWWDIR}/config.php"
chmod 0640 "${MOODLE_WWWDIR}/config.php"

# Garantir que o dataroot exista com dono/permissao corretos
mkdir -p "$MOODLE_DATAROOT"
chown -R www-data:www-data "$MOODLE_DATAROOT"
chmod 0770 "$MOODLE_DATAROOT"

# -----------------------------------------------------------------------------
# 3. Checar a tabela mdl_config (PDO)
#    exit 0 = instalado | exit 1 = tabela ausente | exit 2 = falha de conexão.
#    Falha de conexão NÃO pode ser confundida com "não instalado": nesse caso
#    o contêiner encerra (a restart policy tenta de novo), em vez de tentar
#    reinstalar sobre um banco que talvez já esteja instalado.
# -----------------------------------------------------------------------------
echo "[entrypoint] Verificando se o banco ja esta instalado (mdl_config) ..."

set +e
php -r '
    try {
        $pdo = new PDO(
            sprintf("pgsql:host=%s;port=%d;dbname=%s", $argv[1], (int)$argv[2], $argv[3]),
            $argv[4], $argv[5],
            [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]
        );
    } catch (Throwable $e) {
        fwrite(STDERR, "[entrypoint] ERRO de conexao: " . $e->getMessage() . PHP_EOL);
        exit(2);
    }
    $found = (int) $pdo->query(
        "SELECT CASE WHEN to_regclass(\x27mdl_config\x27) IS NULL THEN 0 ELSE 1 END"
    )->fetchColumn();
    exit($found === 1 ? 0 : 1);
' "$DB_HOST" "$DB_PORT" "$DB_NAME" "$DB_USER" "$DB_PASS"
DB_STATE=$?
set -e

if [ "$DB_STATE" -ne 0 ] && [ "$DB_STATE" -ne 1 ]; then
    echo "[entrypoint] ERRO: nao foi possivel conectar ao PostgreSQL para checar a instalacao." >&2
    exit 1
elif [ "$DB_STATE" -eq 0 ]; then
    echo "[entrypoint] Banco ja instalado (mdl_config presente) — nada a fazer."
else
    # -------------------------------------------------------------------------
    # 4. Instalar o banco via CLI do Moodle, executando como www-data
    # -------------------------------------------------------------------------
    echo "[entrypoint] mdl_config ausente — instalando o banco via install_database.php ..."

    cd "$MOODLE_WWWDIR"

    # Selecionar o mecanismo de troca de usuario disponivel na imagem
    run_as_wwwdata() {
        if command -v runuser >/dev/null 2>&1; then
            runuser -u www-data -- "$@"
        elif command -v gosu >/dev/null 2>&1; then
            gosu www-data "$@"
        elif command -v su-exec >/dev/null 2>&1; then
            su-exec www-data "$@"
        elif command -v setpriv >/dev/null 2>&1; then
            setpriv --reuid=www-data --regid=www-data --clear-groups env HOME=/var/www "$@"
        else
            # Fallback: su do util-linux (presente no Debian da php:8.1-apache)
            su -s /bin/bash www-data -c "$*"
        fi
    }

    # TODO: Ajuste --lang e --shortname conforme a necessidade do site
    run_as_wwwdata php admin/cli/install_database.php \
        --agree-license \
        --lang=en \
        --adminuser="$MOODLE_USERNAME" \
        --adminpass="$MOODLE_PASSWORD" \
        --adminemail="$MOODLE_ADMIN_EMAIL" \
        --fullname="$MOODLE_SITE_NAME" \
        --shortname=moodle

    echo "[entrypoint] Instalacao concluida com exito."
fi

# -----------------------------------------------------------------------------
# 5. Repassar o controle ao entrypoint oficial do PHP (apache2-foreground)
# -----------------------------------------------------------------------------
# Sem argumentos (CMD vazio), docker-php-entrypoint não faz nada e o contêiner
# sai com código 0; garante o servidor web como comando padrão.
if [ "$#" -eq 0 ]; then
    set -- apache2-foreground
fi
echo "[entrypoint] Iniciando o servidor web (docker-php-entrypoint $*)..."
exec docker-php-entrypoint "$@"
