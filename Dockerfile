# Dockerfile para Folha de Ponto - Multi-stage build para otimização

# Estágio 1: Builder
FROM python:3.12-slim AS builder

WORKDIR /app

# Instala dependências do sistema
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copia requirements
COPY requirements.txt .

# Instala dependências Python
RUN pip install --no-cache-dir --user -r requirements.txt

# Estágio 2: Runtime (imagem final mais leve)
FROM python:3.12-slim

WORKDIR /app

# Usuário sem privilégios e dependências isoladas do root.
RUN groupadd --system folha && useradd --system --gid folha --home-dir /home/folha folha
COPY --from=builder /root/.local /home/folha/.local

# Copia código da aplicação
COPY . .

# Instala modelos YuNet/SFace e runtime ORT Web com hashes fixados. O diretorio
# dados/ nao entra no contexto para evitar dados reais, portanto os artefatos
# oficiais precisam ser preparados dentro da imagem.
RUN python scripts/dev/instalar_modelos_reconhecimento_facial.py \
    && mkdir -p /opt/modelos_face \
    && cp -a dados/modelos_face/. /opt/modelos_face/ \
    && find /opt/modelos_face -type f -exec chmod 0644 {} +

# Define PATH para encontrar as dependências instaladas
ENV PATH=/home/folha/.local/bin:$PATH \
    HOME=/home/folha \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=app.py \
    FLASK_ENV=production

# Cria diretórios necessários
RUN mkdir -p dados/backup runtime documentação \
    && chown -R folha:folha /app /home/folha

USER folha

# Expõe porta
EXPOSE 5000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=5)" || exit 1

# Comando para iniciar a aplicação
CMD ["python", "app.py"]
