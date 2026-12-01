"""
Completa citas.paciente_edad en las citas creadas antes de que existiera la
columna (las nuevas la guardan al agendar). Se ejecuta una vez al arrancar, en
segundo plano y sin bloquear el servicio.

- Una consulta a user-service por paciente, no por cita.
- Si user-service no responde, se detiene: lo pendiente se completa en el
  próximo arranque. Pacientes sin fecha de nacimiento quedan sin edad
  ("Sin dato" en el dashboard).
- Con varias réplicas puede correr en paralelo: escriben el mismo valor.
"""

import logging

from sqlalchemy.orm import Session

from src.clients import user_client
from src.models.cita import Cita
from src.services.scheduling_service import edad_en

logger = logging.getLogger(__name__)


def completar_edades(db: Session, lote: int = 5000) -> int:
    citas = (
        db.query(Cita)
        .filter(Cita.paciente_edad.is_(None))
        .order_by(Cita.id)
        .limit(lote)
        .all()
    )
    usuarios: dict[int, dict | None] = {}
    completadas = 0
    for cita in citas:
        paciente_id = cita.beneficiario_id or cita.afiliado_id
        if paciente_id not in usuarios:
            usuario, error = user_client.get_user(paciente_id)
            if error and error != user_client.USER_NOT_FOUND:
                logger.warning("[Edades] user-service no disponible (%s); se reintenta al próximo arranque", error)
                break
            usuarios[paciente_id] = usuario
        usuario = usuarios[paciente_id]
        if usuario:
            edad = edad_en(usuario.get("fecha_nacimiento"), cita.fecha)
            if edad is not None:
                cita.paciente_edad = edad
                completadas += 1
    db.commit()
    if completadas:
        logger.info("[Edades] %d cita(s) completadas con la edad del paciente", completadas)
    return completadas
