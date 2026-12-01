"""Afiliado — schedule new appointment."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from src.config.database import get_db
from src.services.token_service import TokenInvalido, verify_token
from src.services.scheduling_service import SchedulingService
from src.schemas import AgendarCita

router = APIRouter(tags=["Agendamiento"])
_bearer = HTTPBearer()


def require_afiliado(credentials: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    try:
        payload = verify_token(credentials.credentials)
    except TokenInvalido as exc:
        raise HTTPException(status_code=401, detail=exc.detalle)
    if payload.get("role") != "afiliado":
        raise HTTPException(status_code=403, detail="Acceso restringido a afiliados")
    return payload


@router.post("/api/citas", status_code=201)
def agendar(
    body: AgendarCita,
    payload: dict = Depends(require_afiliado),
    db: Session = Depends(get_db),
):
    return SchedulingService(db).agendar(int(payload["sub"]), body.model_dump(exclude_none=True))
