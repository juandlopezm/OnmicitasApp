"""
Lista de espera (ADR-0002).

  Paciente  /api/lista-espera             (token de afiliado)
  Admin     /api/admin/lista-espera       (token de administrador)
  Oferta    /api/ofertas-cupo/{token}     (público: el token de un solo uso ES la credencial)
"""

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from src.config.database import get_db
from src.models.lista_espera import ESTADOS_SOLICITUD
from src.paginacion import LIMITE_MAXIMO
from src.routers.admin_citas import require_admin
from src.routers.management import require_afiliado
from src.schemas_lista_espera import (
    CambioPrioridad, CupoAceptado, OfertaPublica, OfertaResumen, Solicitud, SolicitudCrear, SolicitudCrearAdmin,
)
from src.services.lista_espera_service import ListaEsperaService
from src.services.ofertas_service import OfertasService

router = APIRouter(tags=["Lista de espera"])


def _resumen_oferta(oferta) -> OfertaResumen:
    return OfertaResumen(
        id=oferta.id, horario_id=oferta.horario_id, estado=oferta.estado, fecha=oferta.fecha,
        hora_inicio=oferta.hora_inicio.strftime("%H:%M"), medico_nombre=oferta.medico_nombre,
        sede_nombre=oferta.sede_nombre, enviada_en=oferta.enviada_en, vence_en=oferta.vence_en,
        respondida_en=oferta.respondida_en, cita_id=oferta.cita_id,
    )


# ── Paciente ──────────────────────────────────────────────────────────────────

@router.post("/api/lista-espera", status_code=201, response_model=Solicitud)
def anotarse(body: SolicitudCrear, payload: dict = Depends(require_afiliado), db: Session = Depends(get_db)):
    return ListaEsperaService(db).crear(int(payload["sub"]), body).to_dict()


@router.get("/api/lista-espera", response_model=list[Solicitud])
def mis_solicitudes(payload: dict = Depends(require_afiliado), db: Session = Depends(get_db)):
    return [s.to_dict() for s in ListaEsperaService(db).de_afiliado(int(payload["sub"]))]


@router.delete("/api/lista-espera/{solicitud_id}", response_model=Solicitud)
def salir(solicitud_id: int, payload: dict = Depends(require_afiliado), db: Session = Depends(get_db)):
    return ListaEsperaService(db).cancelar(solicitud_id, afiliado_id=int(payload["sub"])).to_dict()


# ── Administrador ─────────────────────────────────────────────────────────────

@router.get("/api/admin/lista-espera", response_model=list[Solicitud])
def listar(
    response: Response,
    estado: str | None = Query(None, pattern="^(" + "|".join(ESTADOS_SOLICITUD) + ")$"),
    especialidad_id: int | None = Query(None, ge=1),
    q: str | None = Query(None, max_length=100),
    pagina: int | None = Query(None, ge=1),
    limite: int | None = Query(None, ge=1, le=LIMITE_MAXIMO),
    _: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Activas primero, por prioridad y antigüedad. El total va en X-Total-Count."""
    solicitudes, total = ListaEsperaService(db).buscar(estado, especialidad_id, q, pagina, limite)
    response.headers["X-Total-Count"] = str(total)
    return [s.to_dict() for s in solicitudes]


@router.post("/api/admin/lista-espera", status_code=201, response_model=Solicitud)
def anotar_afiliado(body: SolicitudCrearAdmin, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    servicio = ListaEsperaService(db)
    return servicio.crear(body.afiliado_id, body, prioridad=body.prioridad, creado_por="admin").to_dict()


@router.put("/api/admin/lista-espera/{solicitud_id}/prioridad", response_model=Solicitud)
def priorizar(solicitud_id: int, body: CambioPrioridad, _: dict = Depends(require_admin),
              db: Session = Depends(get_db)):
    return ListaEsperaService(db).cambiar_prioridad(solicitud_id, body.prioridad).to_dict()


@router.delete("/api/admin/lista-espera/{solicitud_id}", response_model=Solicitud)
def retirar(solicitud_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return ListaEsperaService(db).cancelar(solicitud_id).to_dict()


@router.get("/api/admin/lista-espera/{solicitud_id}/ofertas", response_model=list[OfertaResumen])
def historial_ofertas(solicitud_id: int, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return [_resumen_oferta(o) for o in ListaEsperaService(db).ofertas_de(solicitud_id)]


# ── Oferta (público, con el token del enlace) ─────────────────────────────────

@router.get("/api/ofertas-cupo/{token}", response_model=OfertaPublica)
def ver_oferta(token: str, db: Session = Depends(get_db)):
    return OfertasService(db).ver(token)


@router.post("/api/ofertas-cupo/{token}/aceptar", response_model=CupoAceptado)
def aceptar_oferta(token: str, db: Session = Depends(get_db)):
    return OfertasService(db).aceptar(token)


@router.post("/api/ofertas-cupo/{token}/rechazar", status_code=204)
def rechazar_oferta(token: str, db: Session = Depends(get_db)):
    OfertasService(db).rechazar(token)
    return Response(status_code=204)
