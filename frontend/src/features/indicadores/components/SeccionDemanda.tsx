import { numero } from '../formato'
import type { Bloque, EstadisticasCitas } from '../types'
import { ListaBarras } from './ListaBarras'
import { MapaCalor } from './MapaCalor'
import { Medidor } from './Medidor'
import { Panel } from './Panel'
import { Tabla } from './Tabla'

export function SeccionDemanda({ citas }: { citas: Bloque<EstadisticasCitas> }) {
  const d = citas.datos
  const vacio = !!d && d.resumen.total === 0
  const totalCanceladas = d?.cancelacion_anticipacion.reduce((s, g) => s + g.total, 0) ?? 0
  const r = d?.efecto_recordatorio
  return (
    <section className="flex flex-col gap-3" aria-labelledby="titulo-demanda">
      <h2 id="titulo-demanda" className="text-base font-semibold">Demanda e inasistencia</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <Panel className="md:col-span-2" titulo="Demanda por día y hora"
               subtitulo="Citas según el día de la semana y la hora de inicio: dónde se concentra la demanda"
               error={citas.error} vacio={vacio}>
          {d && <MapaCalor celdas={d.demanda_dia_hora} />}
        </Panel>

        <Panel titulo="¿Con cuánta anticipación se cancela?"
               subtitulo="Las cancelaciones de último momento son cupos difíciles de volver a ocupar"
               error={citas.error} vacio={!!d && totalCanceladas === 0}>
          {d && (
            <ListaBarras etiqueta="Cancelaciones por anticipación"
                         filas={d.cancelacion_anticipacion.map(g => ({ clave: g.clave, nombre: g.nombre, valor: g.total }))} />
          )}
        </Panel>

        <Panel titulo="Efecto del recordatorio" subtitulo="% de inasistencia de las citas ya resueltas"
               error={citas.error}
               vacio={!!r && r.con_recordatorio_resueltas + r.sin_recordatorio_resueltas === 0}>
          {r && (
            <div className="flex flex-col gap-4">
              <Medidor etiqueta="Con recordatorio" pct={r.con_recordatorio_pct_inasistencia}
                       detalle={`${numero(r.con_recordatorio_resueltas)} citas resueltas`} />
              <Medidor etiqueta="Sin recordatorio" pct={r.sin_recordatorio_pct_inasistencia}
                       detalle={`${numero(r.sin_recordatorio_resueltas)} citas resueltas`} />
            </div>
          )}
        </Panel>

        <Panel className="md:col-span-2" titulo="Pacientes con inasistencia repetida"
               subtitulo="2 o más inasistencias en el periodo" error={citas.error}>
          {d && (
            <Tabla etiqueta="Pacientes con inasistencia repetida" filas={d.inasistencia_repetida}
                   clave={p => p.paciente_id} vacio="Ningún paciente con inasistencias repetidas en el periodo."
                   columnas={[
                     { titulo: 'Paciente', celda: p => p.nombre },
                     { titulo: 'Inasistencias', celda: p => numero(p.inasistencias), numerica: true },
                   ]} />
          )}
        </Panel>
      </div>
    </section>
  )
}
