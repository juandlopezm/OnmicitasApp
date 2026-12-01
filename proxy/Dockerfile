# Proxy público (TLS): versión EXACTA y al día (1.27 estaba varias versiones atrás).
# La CI valida esta configuración con `nginx -t` y escanea la imagen con Trivy.
FROM nginx:1.31.10-alpine

# openssl needed for self-signed cert generation in dev
RUN apk add --no-cache openssl

COPY nginx.conf /etc/nginx/nginx.conf
COPY generate_certs.sh /docker-entrypoint.d/10-generate-certs.sh
RUN chmod +x /docker-entrypoint.d/10-generate-certs.sh

RUN mkdir -p /etc/nginx/ssl

EXPOSE 80 443
