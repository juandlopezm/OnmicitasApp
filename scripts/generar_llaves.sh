#!/bin/sh
# Genera el par de llaves RS256 de los JWT.
#
#   private.pem → services/auth-service/keys/  (firma; NUNCA se sube a git)
#   public.pem  → auth-service, user-service, appointment-service,
#                 medical-service y kong        (verificación)
#
# Uso (desde la raíz del repo, en Git Bash / Linux / macOS):
#   sh scripts/generar_llaves.sh           # solo si aún no existe private.pem
#   sh scripts/generar_llaves.sh --force   # rota las llaves (invalida todos los tokens)
set -e

cd "$(dirname "$0")/.."
PRIVADA="services/auth-service/keys/private.pem"
DESTINOS="services/auth-service/keys services/user-service/keys services/appointment-service/keys services/medical-service/keys kong/keys"

if [ -f "$PRIVADA" ] && [ "$1" != "--force" ]; then
  echo "Ya existe $PRIVADA. Usa --force para generar un par nuevo."
  exit 0
fi

mkdir -p "$(dirname "$PRIVADA")"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$PRIVADA"
chmod 600 "$PRIVADA" 2>/dev/null || true

TMP_PUB="$(mktemp)"
openssl pkey -in "$PRIVADA" -pubout -out "$TMP_PUB"
for dir in $DESTINOS; do
  mkdir -p "$dir"
  cp "$TMP_PUB" "$dir/public.pem"
done
rm -f "$TMP_PUB"

echo "Llaves generadas:"
echo "  privada: $PRIVADA (ignorada por git)"
for dir in $DESTINOS; do echo "  pública: $dir/public.pem"; done
echo "Reconstruye kong (docker compose up --build) para que tome la nueva pública."

# auth-service corre como el uid 10001 (no root) y lee la privada desde un
# volumen montado. En Docker Desktop (Windows/macOS) no hace falta nada; en
# Linux los permisos del archivo se respetan y con 600 el contenedor no podría
# leerla.
if [ "$(uname -s)" = "Linux" ]; then
  echo ""
  echo "Linux: dale la privada al usuario del contenedor (uid 10001):"
  echo "  sudo chown 10001 $PRIVADA"
fi
