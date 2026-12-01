"""
SchedulingService — fachada de la gestión de citas.

Es la puerta de entrada que usan los routers y otros módulos (lista de espera);
no contiene reglas: cada operación delega en su caso de uso (src/services/citas),
cada uno con una sola responsabilidad y sus dependencias inyectadas:

  agendar        → AgendarCita        (Saga de creación)
  cancelar       → CancelarCita
  reagendar      → ReagendarCita      (Saga de cambio de horario)
  cambiar_estado → CambiarEstadoCita

Las dependencias externas (medical-service, user-service) llegan por constructor;
por defecto, los clientes HTTP reales.
"""

from sqlalchemy.orm import Session

from src.clients import medical_client, user_client
from src.services.citas.agendar import AgendarCita
from src.services.citas.cambiar_estado import CambiarEstadoCita
from src.services.citas.cancelar import CancelarCita
from src.services.citas.puertos import CatalogoMedico, DirectorioUsuarios
from src.services.citas.reagendar import ReagendarCita


class SchedulingService:
    def __init__(self, db: Session, catalogo: CatalogoMedico = medical_client,
                 directorio: DirectorioUsuarios = user_client):
        self._dependencias = (db, catalogo, directorio)

    def agendar(self, afiliado_id: int, body: dict, admin: bool = False) -> dict:
        return AgendarCita(*self._dependencias).ejecutar(afiliado_id, body, admin)

    def cancelar(self, cita_id: int, afiliado_id: int | None = None, admin: bool = False) -> dict:
        return CancelarCita(*self._dependencias).ejecutar(cita_id, afiliado_id, admin)

    def reagendar(self, cita_id: int, body: dict, afiliado_id: int | None = None, admin: bool = False) -> dict:
        return ReagendarCita(*self._dependencias).ejecutar(cita_id, body, afiliado_id, admin)

    def cambiar_estado(self, cita_id: int, nuevo_estado) -> dict:
        return CambiarEstadoCita(*self._dependencias).ejecutar(cita_id, nuevo_estado)
