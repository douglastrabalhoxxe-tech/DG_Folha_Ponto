# Dockerfile — DG Folha Ponto
#
# Empacota a aplicação JUNTO com os dados de produção (banco SQLite, fotos,
# biometria e modelos faciais). Os segredos (vapid_keys.json, .env, config.ini)
# NÃO são embutidos: vêm de variáveis de ambiente / volume no runtime.
#
# ATENÇÃO: uma imagem construída com este Dockerfile contém DADOS REAIS.
# Publique-a APENAS em registro PRIVADO. Nunca envie para registro público.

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

# Copia código + dados de produção (dados/ entra por causa do .dockerignore)
COPY . .

# Cópia de semente para Kiri/K8s: quando o PVC nascer vazio, o initContainer
# copia /app/seed/dados para o volume (sem sobrescrever dados existentes).
RUN mkdir -p /app/seed \
    && cp -a /app/dados /app/seed/dados \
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

ENV PATH=/home/folha/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=app.py \
    FLASK_ENV=production \
    FOLHA_PONTO_HOST=0.0.0.0

USER folha

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=5)" || exit 1

CMD ["python", "app.py"]