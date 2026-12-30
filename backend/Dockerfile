# One image for the whole app: FastAPI plus the built React files.
# Build from the REPO ROOT, because both backend/ and frontend/ are needed:
#   docker build -f backend/Dockerfile -t ghcr.io/ajruplinger/accessible-sidewalk-map:latest .

# ---- Stage 1: build the frontend ----------------------------------------------------------
# Node is only needed to produce static files. Nothing from this stage reaches the final image
# except the dist/ folder copied out of it below. Node 22 matches ci.yml.
FROM node:22-slim AS frontend
WORKDIR /srv/frontend
# Copy the dependency lists first: Docker caches each step, so npm ci only reruns when they change.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: the image that runs in production -------------------------------------------
FROM python:3.12-slim
# Print logs immediately (no buffering) and don't write .pyc files.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# The folders mirror the repo (backend/ next to frontend/), so a path worked out relative to a
# source file is the same on a laptop and in the container.
WORKDIR /srv/backend

# Install dependencies before copying the code, for the same caching reason as above. The package
# needs an app/ folder to install, so an empty one stands in until the real code is copied over it.
# -e ("editable") makes Python import from this folder instead of a second copy in site-packages.
COPY backend/pyproject.toml ./
RUN mkdir app && touch app/__init__.py && pip install --no-cache-dir -e .

COPY backend/ ./
COPY --from=frontend /srv/frontend/dist /srv/frontend/dist

# Run as an ordinary user, so a bug in the app doesn't hand an attacker root in the container.
# The code stays owned by root (read-only to the app). Only the importer's download cache is
# writable: data/ at the repo root, or inside backend/ if the path is relative to where it runs.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /srv/data /srv/backend/data \
    && chown appuser /srv/data /srv/backend/data
USER appuser

EXPOSE 8000

# Docker marks the container healthy once /health answers. urlopen raises (exit code 1) on
# connection errors and HTTP error codes. Python is used because the slim image has no curl.
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# One worker process on purpose: the graph and the rate limiter live in that process's memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
