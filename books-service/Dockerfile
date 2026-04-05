# ============================================
# Dockerfile multi-stage pour books-service
# ============================================
# Pourquoi multi-stage ?
# - Stage "builder" : installe les dépendances (nécessite compilateurs, outils de build)
# - Stage "runtime" : ne garde QUE ce qui est nécessaire pour tourner
# Résultat : image finale ~80 MB au lieu de ~400 MB, surface d'attaque réduite.

# ----- Stage 1 : builder -----
FROM python:3.12-slim AS builder

WORKDIR /app

# On installe d'abord les deps, PUIS on copie le code.
# Pourquoi dans cet ordre ? Docker cache chaque layer.
# Si on change juste du code Python, on ne réinstalle pas toutes les deps : build bcp plus rapide.
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ----- Stage 2 : runtime -----
FROM python:3.12-slim

# Créer un user non-root : sécurité fondamentale.
# Si un attaquant compromet l'app, il est contained dans un user limité, pas root.
RUN useradd -m -u 1000 appuser

WORKDIR /app

# On récupère UNIQUEMENT les packages installés du stage builder
COPY --from=builder /install /usr/local

# Copier le code applicatif
COPY --chown=appuser:appuser app/ ./app/

# Passer à l'user non-root AVANT de lancer l'app
USER appuser

# Documentation : le port exposé (n'ouvre rien tout seul, c'est juste informatif)
EXPOSE 8000

# Healthcheck Docker (différent du healthcheck Kubernetes, mais utile en dev local)
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

# CMD vs ENTRYPOINT : CMD peut être override au `docker run`, ENTRYPOINT non.
# On utilise CMD pour laisser la flexibilité de changer le port depuis k8s.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]