#!/bin/sh
# Crea .env a partir de .env.example con contraseñas aleatorias.
#
# Uso (desde la raíz del repo, en Git Bash / Linux / macOS):
#   sh scripts/generar_env.sh
#
# Si .env ya existe NO lo modifica (sus contraseñas deben coincidir con las de
# los volúmenes de Postgres ya creados).
set -e

cd "$(dirname "$0")/.."

if [ -f .env ]; then
  echo ".env ya existe: no se modifica. Bórrelo a mano si quiere generar uno nuevo."
  exit 0
fi

TMP=".env.tmp.$$"
cp .env.example "$TMP"
# Cada valor "cambiar_..." se reemplaza por 32 caracteres hexadecimales aleatorios
for marcador in $(grep -o 'cambiar_[a-z]*' .env.example | sort -u); do
  clave="$(openssl rand -hex 16)"
  sed "s/=${marcador}\$/=${clave}/" "$TMP" > "$TMP.2" && mv "$TMP.2" "$TMP"
done
mv "$TMP" .env
chmod 600 .env 2>/dev/null || true

echo ".env creado con contraseñas aleatorias (no se sube a git)."
