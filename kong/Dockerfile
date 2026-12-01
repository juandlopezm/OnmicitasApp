FROM kong:3.7

USER root
# Parches de seguridad de Ubuntu publicados después de la imagen base (apt, gpgv,
# git…): la CI falla con CRITICAL/HIGH que tengan parche. Subir de versión mayor
# de Kong es un cambio aparte (configuración y plugins).
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
COPY kong.yml /etc/kong/kong.yml
COPY keys/public.pem /etc/kong/keys/public.pem
USER kong
