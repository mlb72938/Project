# syntax=docker/dockerfile:1
# ---- build stage ----
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY . .
ARG APP_VERSION=dev
ARG GIT_SHA=local
ENV VITE_APP_VERSION=$APP_VERSION \
    VITE_GIT_SHA=$GIT_SHA
RUN npm run build

# ---- runtime stage：nginx 提供靜態檔並反向代理 /api ----
FROM nginx:1.31-alpine
ARG APP_VERSION=dev
ARG GIT_SHA=local
LABEL org.opencontainers.image.title="fin-analyzer-frontend" \
      org.opencontainers.image.version=$APP_VERSION \
      org.opencontainers.image.revision=$GIT_SHA \
      org.opencontainers.image.source="https://github.com/mlb72938/Project"
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
# 用 127.0.0.1：Alpine 的 wget 會把 localhost 解析成 ::1
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
