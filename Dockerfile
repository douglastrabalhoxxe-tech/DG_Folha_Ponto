# Dockerfile — DG Folha Ponto
#
# Imagem SEM dados: banco SQLite, fotos e biometria NÃO são embutidos. A semente
# vem de um diretório do host montado em /app/seed/dados (somente leitura) e é
# copiada para o volume de dados só na primeira execução.
# Segredos (vapid_keys.json, .env, config.ini) também não entram.

# ---- Estágio 1: builder (dependências) ----
FROM python:3.12-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# ---- Estágio 2: runtime ----
FROM python:3.12-slim

WORKDIR /app

# Usuário sem privilégios
RUN groupadd --system folha && useradd --system --gid folha --home-dir /home/folha folha
COPY --from=builder /root/.local /home/folha/.local

# Copia o código (dados/ fica de fora pelo .dockerignore)
COPY . .

# Ponto de montagem da semente (somente leitura, fornecida pelo host)
RUN mkdir -p /app/seed/dados \
    && chown -R folha:folha /app /home/folha

# Diretórios de runtime e permissões
RUN mkdir -p dados/backup runtime documentacao \
    && chown -R folha:folha /app /home/folha

# Build info: versão/commit/branch exibidos no login e em /api/v1/system/health.
# APP_VERSION vazio -> cai no arquivo VERSION copiado do contexto.
# Passe no build: --build-arg GIT_COMMIT=$(git rev-parse --short HEAD) --build-arg APP_BRANCH=$(git branch --show-current)
ARG APP_VERSION=""
ARG GIT_COMMIT="unknown"
ARG APP_BRANCH="unknown"
LABEL org.opencontainers.image.title="DG Folha Ponto" \
    org.opencontainers.image.source="https://github.com/douglastrabalhoxxe-tech/DG_Folha_Ponto" \
    org.opencontainers.image.version="${APP_VERSION}" \
    org.opencontainers.image.revision="${GIT_COMMIT}"
RUN set -e; \
    VER="${APP_VERSION}"; \
    if [ -z "${VER}" ]; then VER="$(cat /app/VERSION 2>/dev/null || echo 0.0.0)"; fi; \
    printf '{"version":"%s","commit":"%s","branch":"%s"}\n' \
        "${VER}" "${GIT_COMMIT}" "${APP_BRANCH}" > /app/.build_info.json; \
    chown folha:folha /app/.build_info.json

# TZ: timestamp gravado sem fuso e lido como America/Sao_Paulo. Em UTC
# (padrao da imagem) o timeout de inatividade conta 3h a menos e nao dispara.
ENV PATH=/home/folha/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=app.py \
    FLASK_ENV=production \
    TZ=America/Sao_Paulo \
    FOLHA_PONTO_HOST=0.0.0.0

USER folha

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=5)" || exit 1

CMD ["python", "app.py"]