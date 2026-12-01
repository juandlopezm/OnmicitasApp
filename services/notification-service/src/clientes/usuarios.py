"""
Consulta el contacto (nombre, correo, teléfono) del titular en user-service:
GET {USER_SERVICE_URL}/internal/users/{id} — endpoint interno, no expuesto por Kong.
"""

import json
import logging
import time
import urllib.error
import urllib.request

from src.canales.base import Contacto

logger = logging.getLogger(__name__)


class ContactoNoDisponible(RuntimeError):
    """user-service no respondió: se notifica sin datos de contacto."""


def obtener_contacto(afiliado_id, base_url: str, intentos: int = 2, espera: float = 1.0,
                     dormir=time.sleep) -> Contacto:
    """
    - Sin afiliado_id o sin USER_SERVICE_URL → Contacto vacío.
    - 404 (afiliado borrado) → Contacto vacío, no es un error.
    - Error de red o 5xx → reintenta; si sigue fallando lanza ContactoNoDisponible.
    """
    try:
        afiliado_id = int(afiliado_id)
    except (TypeError, ValueError):
        return Contacto()
    if not base_url:
        return Contacto(afiliado_id=afiliado_id)

    url = f"{base_url.rstrip('/')}/internal/users/{afiliado_id}"
    ultimo_error = ""
    for intento in range(1, intentos + 1):
        try:
            with urllib.request.urlopen(url, timeout=5) as respuesta:
                datos = json.loads(respuesta.read())
            nombre = f"{datos.get('nombres') or ''} {datos.get('apellidos') or ''}".strip()
            return Contacto(
                afiliado_id=afiliado_id,
                nombre=nombre,
                correo=datos.get("correo") or None,
                telefono=datos.get("telefono") or None,
            )
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                logger.warning("[Notificaciones] El afiliado %s no existe en user-service", afiliado_id)
                return Contacto(afiliado_id=afiliado_id)
            ultimo_error = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            ultimo_error = f"{type(exc).__name__}: {exc}"
        if intento < intentos:
            dormir(espera)
    raise ContactoNoDisponible(f"user-service no respondió ({ultimo_error})")
