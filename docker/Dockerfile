# =============================================================================
# Dockerfile — Moodle 4.1 customizado com extensões PHP obrigatórias
# Base: php:8.1-apache (imagem oficial PHP com Apache)
#
# Referência de extensões obrigatórias:
#   https://moodledev.io/docs/gettingstarted/requirements
#
# Requisitos: 1.5 (Moodle 4.1+), 1.11 (extensões PHP obrigatórias), 2.4 (# TODO:)
# =============================================================================

FROM php:8.1-apache

ENV MOODLE_VERSION=4.1

# -----------------------------------------------------------------------------
# Instala as dependências de sistema, compila as extensões PHP obrigatórias
# do Moodle 4.x e grava os arquivos ini de produção — tudo em um único RUN
# (consolidação exigida pelo hadolint, regra DL3059: RUNs consecutivos).
#
# Justificativa do pragma DL3008 (pacotes sem versão pinada): os pacotes do
# sistema são do Debian do base image (php:8.1-apache, Debian bookworm) e são
# resolvidos pelos repositórios oficiais da distribuição; pinar todas as
# libs (-dev) exigiria rebuilde frequente a cada atualização de segurança do
# Debian, sem ganho real de reprodutibilidade (a tag do base image já é fixa).
# Além disso, o CI lê o Dockerfile por stdin (docker run -i hadolint/hadolint
# < docker/Dockerfile), logo um arquivo .hadolint.yaml NÃO seria lido — o
# pragma inline é a única forma de suprimir a regra.
#
# Extensões NÃO instaladas explicitamente pois já vêm embutidas no PHP:
#   - iconv (built-in), openssl (built-in), ctype (built-in),
#     zlib (built-in), json (built-in no PHP 8+)
# -----------------------------------------------------------------------------
# hadolint ignore=DL3008
RUN apt-get update && apt-get install -y --no-install-recommends \
    # pkg-config — necessário para que o configure do PHP encontre as bibliotecas
    pkg-config \
    # Dependência de oniguruma para a extensão mbstring (codificação multibyte)
    libonig-dev \
    # Dependência de libzip para a extensão zip
    libzip-dev \
    # Dependência de libicu para a extensão intl (internacionalização)
    libicu-dev \
    # Dependência de libpq para a extensão pdo_pgsql (PostgreSQL)
    libpq-dev \
    # Dependências de libpng e libjpeg para a extensão gd (imagens)
    libpng-dev \
    libjpeg-dev \
    # Dependência de libsodium para a extensão sodium (criptografia Moodle 4.1+)
    libsodium-dev \
    # Dependência de libxml2 para a extensão simplexml
    libxml2-dev \
    # Dependência de libcurl para a extensão curl
    libcurl4-openssl-dev \
    # Ferramentas de rede e utilitários gerais
    curl \
    unzip \
    git \
    && rm -rf /var/lib/apt/lists/* \
    # Configura a extensão gd com suporte a JPEG
    # (necessário antes do install para habilitar libjpeg)
    && docker-php-ext-configure gd --with-jpeg \
    # Instala as extensões PHP obrigatórias para o Moodle 4.x
    && docker-php-ext-install \
    # Codificação multibyte de strings (obrigatório para i18n no Moodle)
    mbstring \
    # Cliente HTTP (utilizado para integração de plugins e notificações)
    curl \
    # Compressão/descompressão de arquivos ZIP (upload de plugins/cursos)
    zip \
    # Parsing de XML simples (feeds RSS e comunicação SOAP)
    simplexml \
    # Internacionalização e formatação de datas/números por locale
    intl \
    # Driver PDO para PostgreSQL (conexão com o banco de dados)
    pdo_pgsql \
    # Driver nativo PostgreSQL (é o que o Moodle usa: dbtype "pgsql")
    pgsql \
    # Processamento de imagens (thumbnails, avatares de usuários)
    gd \
    # Cache de opcodes PHP (melhora performance de produção)
    opcache \
    # Funções criptográficas modernas (obrigatório no Moodle 4.1+)
    sodium \
    # OPcache com parâmetros recomendados para o Moodle em produção
    && { \
        echo 'opcache.enable=1'; \
        echo 'opcache.memory_consumption=256'; \
        echo 'opcache.interned_strings_buffer=16'; \
        echo 'opcache.max_accelerated_files=10000'; \
        echo 'opcache.revalidate_freq=60'; \
        echo 'opcache.use_cwd=1'; \
    } > /usr/local/etc/php/conf.d/opcache-recommended.ini \
    # PHP com parâmetros recomendados para o Moodle
    # (max_input_vars elevado é necessário para formulários longos do Moodle)
    && { \
        echo 'max_input_vars=5000'; \
        echo 'post_max_size=128M'; \
        echo 'upload_max_filesize=128M'; \
        echo 'memory_limit=256M'; \
        echo 'max_execution_time=300'; \
    } > /usr/local/etc/php/conf.d/moodle-recommended.ini \
    # Produção: nunca exibir erros no output (vazamento de informação),
    # sempre registrá-los no log (Requisito 2.11 — display_errors=Off,
    # log_errors=On). Carregado por último (99-) para vencer defaults.
    && { \
        echo 'display_errors=Off'; \
        echo 'log_errors=On'; \
    } > /usr/local/etc/php/conf.d/99-moodle.ini

# TODO: Adicione aqui extensões PHP opcionais necessárias para plugins adicionais.
# Exemplos de extensões comuns em ambientes Moodle avançados:
#
#   RUN docker-php-ext-install xmlrpc   # Integração com sistemas externos via XML-RPC
#   RUN pecl install redis && docker-php-ext-enable redis  # Cache Redis/sessões distribuídas
#   RUN pecl install apcu  && docker-php-ext-enable apcu   # Cache local APCu (alternativa ao Redis)
#   RUN docker-php-ext-install ldap     # Autenticação via LDAP/Active Directory

# -----------------------------------------------------------------------------
# Copia o entrypoint customizado (instalação automática do banco, Correção 2)
# já com permissão de execução, sem depender de um RUN chmod extra
# -----------------------------------------------------------------------------
COPY --chmod=755 moodle-entrypoint.sh /usr/local/bin/moodle-entrypoint.sh

# -----------------------------------------------------------------------------
# Baixa e instala o Moodle 4.1 do repositório oficial em /var/www/html
# (DocumentRoot padrão do Apache), cria o moodledata fora do DocumentRoot,
# o symlink /var/www/moodledata para o instalador web, e habilita o mod_rewrite
# — em um único RUN (DL3059)
# -----------------------------------------------------------------------------
RUN curl -fsSL \
    "https://download.moodle.org/download.php/direct/stable401/moodle-latest-401.tgz" \
    -o /tmp/moodle.tgz \
    && tar -xzf /tmp/moodle.tgz -C /tmp \
    && cp -r /tmp/moodle/. /var/www/html/ \
    && rm -rf /tmp/moodle.tgz /tmp/moodle \
    && chown -R www-data:www-data /var/www/html \
    # Cria o diretório moodledata (exigido pelo Moodle) e ajusta permissões
    && mkdir -p /var/moodledata \
    && chown -R www-data:www-data /var/moodledata \
    && chmod 0770 /var/moodledata \
    # Symlink para o instalador web encontrar o dataroot no caminho padrão
    && ln -s /var/moodledata /var/www/moodledata \
    # Habilita o módulo rewrite (obrigatório para URLs limpas)
    && a2enmod rewrite

# -----------------------------------------------------------------------------
# Configuração do VirtualHost customizado (opcional; sem ele, o VirtualHost
# padrão do Apache já aponta para /var/www/html)
# -----------------------------------------------------------------------------
# COPY apache-moodle.conf /etc/apache2/sites-available/000-default.conf

# Porta exposta pelo contêiner (mapeada para 8080 no host via docker-compose.yml)
EXPOSE 80

# -----------------------------------------------------------------------------
# Entrypoint: espera o PostgreSQL, gera o config.php, instala o banco na
# primeira execução e repassa o controle ao entrypoint oficial do PHP
# (`exec docker-php-entrypoint "$@"`), que atende o CMD apache2-foreground.
# O CMD precisa ser declarado de novo: definir ENTRYPOINT zera o CMD herdado
# da imagem base, e sem ele o contêiner sai com código 0 e reinicia em laço.
# -----------------------------------------------------------------------------
ENTRYPOINT ["moodle-entrypoint.sh"]
CMD ["apache2-foreground"]
