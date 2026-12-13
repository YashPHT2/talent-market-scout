FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY scout/ scout/
COPY samples/ samples/
COPY serve.py ./
COPY --from=web /web/dist frontend/dist
RUN useradd --create-home app && mkdir -p /app/.data /app/.cache /app/runs && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["python", "serve.py", "--host", "0.0.0.0"]
