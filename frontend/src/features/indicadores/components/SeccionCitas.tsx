import { mesCorto, numero, porcentaje } from '../formato'
import type { Bloque, EstadisticasCitas, Grupo } from '../types'
import { GraficoColumnas } from './GraficoColumnas'
import { ListaBarras } from './ListaBarras'
import { Panel } from './Panel'
import { Tabla } from './Tabla'

const ESTADOS: [string, string][] = [
  ['completada', 'Atendida'], ['no_asistio', 'No asistió'], ['cancelada', 'Cancelada'],
  ['programada', 'Programada'], ['confirmada', 'Confirmada'], ['pendiente', 'Pendiente'], ['reagendada', 'Reagendada'],
]

const conInasistencia = (g: Grupo) => ({
  clave: g.clave, nombre: g.nombre, valor: g.total,
  detalle: g.pct_inasistencia == null ? undefined : `${porcentaje(g.pct_inasistencia)} inasist.`,
})

export function SeccionCitas({ citas }: { citas: Bloque<EstadisticasCitas> }) {
  const d = citas.datos
  const vacio = !!d && d.resumen.total === 0
  return (
    <section className="flex flex-col gap-3" aria-labelledby="titulo-citas">
      <h2 id="titulo-citas" className="text-base font-semibold">Citas</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <Panel titulo="Citas por mes" subtitulo="Todas las citas del periodo, por mes de la cita"
               error={citas.error} vacio={vacio}>
          {d && (
            <GraficoColumnas etiqueta="Citas por mes" datos={d.por_mes} claveX="mes" formatoX={mesCorto}
                             series={[{ clave: 'total', nombre: 'Citas', color: 'var(--chart-serie)' }]} />
          )}
        </Panel>

        <Panel titulo="Citas por estado" error={citas.error} vacio={vacio}>
          {d && (
            <ListaBarras etiqueta="Citas por estado" filas={
              ESTADOS.filter(([clave]) => d.resumen.por_estado[clave])
                .map(([clave, nombre]) => ({ clave, nombre, valor: d.resumen.por_estado[clave] }))
            } />
          )}
        </Panel>

        <Panel titulo="Por especialidad" subtitulo="Citas y % de inasistencia sobre las resueltas"
               error={citas.error} vacio={vacio}>
          {d && <ListaBarras etiqueta="Citas por especialidad" filas={d.por_especialidad.map(conInasistencia)} />}
        </Panel>

        <Panel titulo="Por sede" error={citas.error} vacio={vacio}>
          {d && <ListaBarras etiqueta="Citas por sede" filas={d.por_sede.map(conInasistencia)} />}
        </Panel>

        <Panel titulo="Médicos con más citas" subtitulo="Los 10 con más citas en el periodo"
               error={citas.error} vacio={vacio}>
          {d && (
            <Tabla etiqueta="Médicos con más citas" filas={d.por_medico} clave={m => m.clave} columnas={[
              { titulo: 'Médico', celda: m => m.nombre },
              { titulo: 'Citas', celda: m => numero(m.total), numerica: true },
              { titulo: 'Atendidas', celda: m => numero(m.completadas), numerica: true },
              { titulo: 'No asistió', celda: m => numero(m.no_asistio), numerica: true },
              { titulo: 'Inasist.', celda: m => porcentaje(m.pct_inasistencia), numerica: true },
            ]} />
          )}
        </Panel>

        <Panel titulo="Canal y tipo de paciente" error={citas.error} vacio={vacio}>
          {d && (
            <div className="flex flex-col gap-5">
              <ListaBarras etiqueta="Citas por canal"
                           filas={d.por_canal.map(g => ({ clave: g.clave, nombre: g.nombre, valor: g.total }))} />
              <ListaBarras etiqueta="Citas por tipo de paciente"
                           filas={d.por_tipo_paciente.map(g => ({ clave: g.clave, nombre: g.nombre, valor: g.total }))} />
            </div>
          )}
        </Panel>
      </div>
    </section>
  )
}
