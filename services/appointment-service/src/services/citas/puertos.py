"""
Contratos de lo que los casos de uso necesitan de otros servicios (inversión de
dependencias). Los módulos src.clients.medical_client y src.clients.user_client
los cumplen tal cual y son la implementación por defecto; una prueba o un
proveedor nuevo solo tiene que cumplir el contrato.
"""

from typing import Protocol


class CatalogoMedico(Protocol):
    """medical-service: horarios, médicos, sedes y bloqueo de horarios (Saga)."""

    def get_horario(self, horario_id: int) -> dict | None: ...

    def get_medico(self, medico_id: int) -> dict | None: ...

    def get_sede(self, sede_id: int) -> dict | None: ...

    def ocupar_horario(self, horario_id: int) -> tuple[dict | None, str | None]: ...

    def liberar_horario(self, horario_id: int) -> None: ...


class DirectorioUsuarios(Protocol):
    """user-service: datos del afiliado. (usuario, None) o (None, mensaje de error)."""

    USER_NOT_FOUND: str

    def get_user(self, user_id: int) -> tuple[dict | None, str | None]: ...
