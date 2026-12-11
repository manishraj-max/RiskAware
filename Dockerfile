# Stage 1: build the dashboard
FROM node:24-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: the API, which also serves the built dashboard
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY riskaware/ riskaware/
COPY --from=web /web/dist web/dist
RUN useradd --create-home appuser
USER appuser
EXPOSE 8000
CMD ["uvicorn", "riskaware.api:app", "--host", "0.0.0.0", "--port", "8000"]
