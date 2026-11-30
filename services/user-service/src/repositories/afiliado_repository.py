from sqlalchemy.orm import Session
from src.models.afiliado import Afiliado
from src.paginacion import filtro_texto, paginar


class AfiliadoRepository:
    def __init__(self, db: Session):
        self.db = db

    def find_by_id(self, afiliado_id: int) -> Afiliado | None:
        return self.db.query(Afiliado).filter(Afiliado.id == afiliado_id).first()

    def find_by_documento(self, tipo: str, numero: str) -> Afiliado | None:
        return (
            self.db.query(Afiliado)
            .filter(Afiliado.tipo_documento == tipo, Afiliado.numero_documento == numero)
            .first()
        )

    def list_all(self, tipo: str | None = None, estado: str | None = None) -> list[Afiliado]:
        return self.buscar(tipo=tipo, estado=estado)[0]

    def buscar(
        self,
        tipo: str | None = None,
        estado: str | None = None,
        texto: str | None = None,
        pagina: int | None = None,
        limite: int | None = None,
    ) -> tuple[list[Afiliado], int]:
        """Filtros + búsqueda por texto + paginación opcional. Devuelve (afiliados, total)."""
        q = self.db.query(Afiliado)
        if tipo:
            q = q.filter(Afiliado.tipo == tipo)
        if estado:
            q = q.filter(Afiliado.estado == estado)
        q = q.filter(*filtro_texto(texto, [
            Afiliado.nombres, Afiliado.apellidos, Afiliado.numero_documento,
        ]))
        return paginar(q.order_by(Afiliado.apellidos, Afiliado.nombres, Afiliado.id), pagina, limite)

    def save(self, afiliado: Afiliado) -> Afiliado:
        self.db.add(afiliado)
        self.db.commit()
        self.db.refresh(afiliado)
        return afiliado

    def delete(self, afiliado: Afiliado) -> None:
        self.db.delete(afiliado)
        self.db.commit()

    def commit(self) -> None:
        self.db.commit()
