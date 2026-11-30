"""
Search Router — admin list and detail endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError
from sqlalchemy.orm import Session

from src.config.database import get_db
from src.paginacion import LIMITE_MAXIMO
from src.repositories.afiliado_repository import AfiliadoRepository
from src.services.afiliado_service import AfiliadoService
from src.schemas import AfiliadoActualizar
from src.services.token_service import verify_token

router = APIRouter(tags=["Admin — Búsqueda"])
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


@router.get("/api/admin/afiliados")
def listar(
    response: Response,
    tipo: str | None = Query(None),
    estado: str | None = Query(None),
    q: str | None = Query(None, max_length=100),
    pagina: int | None = Query(None, ge=1),
    limite: int | None = Query(None, ge=1, le=LIMITE_MAXIMO),
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """
    Sin "pagina"/"limite" devuelve todos (compatibilidad: los selectores de cotizante
    y de paciente usan la lista completa). El total siempre va en X-Total-Count.
    """
    afiliados, total = AfiliadoRepository(db).buscar(
        tipo=tipo, estado=estado, texto=q, pagina=pagina, limite=limite
    )
    response.headers["X-Total-Count"] = str(total)
    return [a.to_dict() for a in afiliados]


@router.get("/api/admin/afiliados/{afiliado_id}")
def detalle(
    afiliado_id: int,
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return AfiliadoService(AfiliadoRepository(db)).obtener(
        afiliado_id, include_beneficiarios=True
    )


@router.put("/api/admin/afiliados/{afiliado_id}")
def actualizar(
    afiliado_id: int,
    body: AfiliadoActualizar,
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return AfiliadoService(AfiliadoRepository(db)).actualizar(
        afiliado_id, body.model_dump(exclude_unset=True)
    )
