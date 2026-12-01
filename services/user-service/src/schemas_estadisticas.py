"""
Contrato del dashboard de afiliados (GET /api/admin/estadisticas/afiliados).

- `por_estado` cuenta todos los afiliados.
- Demografía (tipo, género, edad, ciudad) y cobertura de contacto: solo activos,
  que son la población que puede pedir citas.
Definiciones: docs/adr/0001-dashboard-de-indicadores.md.
"""

from pydantic import BaseModel


class Grupo(BaseModel):
    clave: str
    nombre: str
    total: int


class Mes(BaseModel):
    mes: str  # "2027-03"
    total: int


class Cobertura(BaseModel):
    activos: int
    con_correo: int
    con_telefono: int
    con_ambos: int
    pct_correo: float | None
    pct_telefono: float | None


class EstadisticasAfiliados(BaseModel):
    total: int
    activos: int
    por_estado: list[Grupo]
    por_tipo: list[Grupo]
    por_genero: list[Grupo]
    por_edad: list[Grupo]        # rangos fijos, en orden
    por_ciudad: list[Grupo]      # las 10 con más afiliados activos
    nuevos_por_mes: list[Mes]    # últimos 12 meses, incluidos los meses en cero
    cobertura: Cobertura
