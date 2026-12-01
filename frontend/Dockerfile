# Versiones EXACTAS: cada build es reproducible y se sabe qué corre. Al actualizar,
# cambiar también node-version en .github/workflows/ci.yml (deben coincidir).
#   node 24.23.0 ≥ 24.22.3, que corrige 16 CVE (Node.js security releases, 11/11/2026)

# ── Stage 1: Build ───────────────────────────────────────────────────────────
FROM node:24.23.0-alpine3.24 AS builder

WORKDIR /app

# Instalar dependencias primero (capa cacheada si no cambia package.json)
COPY package*.json ./
RUN npm ci

# Variable de entorno para la URL del backend (se pasa en build time)
ARG VITE_API_URL=http://localhost:5000
ENV VITE_API_URL=$VITE_API_URL

# Copiar el resto del código y construir
COPY . .
RUN npm run build

# ── Stage 2: Producción con Nginx (Node no llega a esta imagen) ───────────────
FROM nginx:1.31.10-alpine

# Parches de seguridad de Alpine publicados después de la imagen base (libxml2…)
RUN apk upgrade --no-cache

# Copiar el build generado por Vite
COPY --from=builder /app/dist /usr/share/nginx/html

# Copiar configuración de Nginx para SPA
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
