"""Validación del paciente: la usan agendar y la lista de espera (mismas reglas, un solo lugar)."""

from fastapi import HTTPException

from src.clients import user_client
from src.services.citas.puertos import DirectorioUsuarios


def obtener_usuario(user_id: int, directorio: DirectorioUsuarios = user_client) -> dict:
    usuario, err = directorio.get_user(user_id)
    if err == directorio.USER_NOT_FOUND:
        raise HTTPException(status_code=404, detail=err)
    if err:
        raise HTTPException(status_code=503, detail=err)
    return usuario


def validar_paciente(afiliado_id: int, beneficiario_id: int | None,
                     directorio: DirectorioUsuarios = user_client) -> tuple[dict, dict | None]:
    """
    El titular debe estar activo y, si la cita es para un beneficiario, que sea
    suyo y esté activo. Devuelve (afiliado, beneficiario o None).
    """
    afiliado = obtener_usuario(afiliado_id, directorio)
    if afiliado.get("estado", "activo") != "activo":
        raise HTTPException(status_code=403, detail="La cuenta del afiliado no está activa")

    beneficiario = None
    if beneficiario_id is not None:
        beneficiario = obtener_usuario(beneficiario_id, directorio)
        if beneficiario.get("tipo") != "beneficiario" or beneficiario.get("cotizante_id") != afiliado_id:
            raise HTTPException(status_code=403, detail="El beneficiario no está asociado a este afiliado")
        if beneficiario.get("estado", "activo") != "activo":
            raise HTTPException(status_code=422, detail="El beneficiario no está activo")
    return afiliado, beneficiario
