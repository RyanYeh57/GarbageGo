# 打包只產生靜態檔，和 CPU 架構無關，所以用建置機器自己的架構跑（在 Mac 上建 amd64 映像檔也快）。
FROM --platform=$BUILDPLATFORM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM caddy:2.11.9-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
