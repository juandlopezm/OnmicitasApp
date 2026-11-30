"""Admin — full appointment management without 24h restriction."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError
from sqlalchemy.orm import Session

from src.config.database import get_db
from src.services.token_service import verify_token
from src.services.scheduling_service import SchedulingService
from src.schemas import AgendarCitaAdmin, CambioEstado
from src.repositories.cita_repository import CitaRepository
from src.paginacion import LIMITE_MAXIMO

router = APIRouter(tags=["Admin — Citas"])
_bearer = HTTPBearer()


def require_admin(credentials: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    try:
        payload = verify_token(credentials.credentials)
    except JWTError as exc:
        detail = "Token expirado" if "expired" in str(exc) else "Token inválido"
        raise HTTPException(status_code=401, detail=detail)
    if payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Acceso restringido a administradores")
    return payload


@router.get("/api/admin/citas")
def listar(
    response: Response,
    estado: str | None = Query(None),
    medico_id: int | None = Query(None),
    desde: date | None = Query(None),
    hasta: date | None = Query(None),
    q: str | None = Query(None, max_length=100),
    pagina: int | None = Query(None, ge=1),
    limite: int | None = Query(None, ge=1, le=LIMITE_MAXIMO),
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """
    Sin "pagina"/"limite" devuelve todas las citas (compatibilidad). El total de
    resultados (con filtros) siempre va en el header X-Total-Count.
    """
    citas, total = CitaRepository(db).buscar(
        estado=estado, medico_id=medico_id, desde=desde, hasta=hasta,
        texto=q, pagina=pagina, limite=limite,
    )
    response.headers["X-Total-Count"] = str(total)
    return [c.to_dict() for c in citas]


@router.post("/api/admin/citas", status_code=201)
def crear(
    body: AgendarCitaAdmin,
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    datos = body.model_dump(exclude_none=True)
    afiliado_id = datos.pop("afiliado_id")
    return SchedulingService(db).agendar(afiliado_id, datos, admin=True)


@router.put("/api/admin/citas/{cita_id}/estado")
def cambiar_estado(
    cita_id: int,
    body: CambioEstado,
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return SchedulingService(db).cambiar_estado(cita_id, body.estado)


@router.delete("/api/admin/citas/{cita_id}/cancelar")
def cancelar_admin(
    cita_id: int,
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return SchedulingService(db).cancelar(cita_id, admin=True)
