import { diaCorto, numero, porcentaje } from '../formato'
import type { Bloque, EstadisticasAgenda } from '../types'
import { GraficoColumnas } from './GraficoColumnas'
import { Medidor } from './Medidor'
import { Panel } from './Panel'
import { Tabla } from './Tabla'

function textoEspera(dias: number | null): string {
  if (dias == null) return 'Sin cupos'
  if (dias === 0) return 'Hoy'
  return dias === 1 ? '1 día' : `${numero(dias)} días`
}

export function SeccionAgenda({ agenda }: { agenda: Bloque<EstadisticasAgenda> }) {
  const d = agenda.datos
  const o = d?.ocupacion
  const sinHorarios = !!o && o.disponibles + o.ocupados + o.bloqueados === 0
  return (
    <section className="flex flex-col gap-3" aria-labelledby="titulo-agenda">
      <h2 id="titulo-agenda" className="text-base font-semibold">Agenda</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <Panel className="md:col-span-2" titulo="Ocupación de la agenda"
               subtitulo="Horarios ocupados sobre los ofrecidos (los bloqueados no cuentan como capacidad)"
               error={agenda.error} vacio={sinHorarios}>
          {d && o && (
            <div className="flex flex-col gap-4">
              <Medidor etiqueta="Ocupación" pct={o.pct_ocupacion}
                       detalle={`${numero(o.ocupados)} ocupados · ${numero(o.disponibles)} libres · ` +
                                `${numero(o.bloqueados)} bloqueados · ${numero(o.ociosos)} pasaron sin usarse`} />
              <GraficoColumnas etiqueta="Horarios por día" datos={d.por_dia} claveX="fecha" formatoX={diaCorto} apilado
                               series={[
                                 { clave: 'ocupados', nombre: 'Ocupados', color: 'var(--chart-serie)' },
                                 { clave: 'disponibles', nombre: 'Libres', color: 'var(--chart-contexto)' },
                               ]} />
            </div>
          )}
        </Panel>

        <Panel titulo="Próximo cupo por especialidad"
               subtitulo="Cuánto espera hoy un paciente que pide cita (respeta la anticipación mínima)"
               error={agenda.error}>
          {d && (
            <Tabla etiqueta="Próximo cupo por especialidad" filas={d.proximo_cupo} clave={c => c.especialidad_id}
                   columnas={[
                     { titulo: 'Especialidad', celda: c => c.especialidad },
                     { titulo: 'Próximo cupo', celda: c => (c.fecha ? `${diaCorto(c.fecha)} · ${c.hora}` : '—') },
                     { titulo: 'Espera', celda: c => textoEspera(c.dias_espera), numerica: true },
                   ]} />
          )}
        </Panel>

        <Panel titulo="Capacidad ociosa por médico" subtitulo="Horarios ofrecidos que pasaron sin usarse"
               error={agenda.error} vacio={sinHorarios}>
          {d && (
            <Tabla etiqueta="Capacidad ociosa por médico" filas={d.por_medico} clave={m => m.medico_id}
                   columnas={[
                     { titulo: 'Médico', celda: m => m.nombre },
                     { titulo: 'Ofrecidos', celda: m => numero(m.ofrecidos), numerica: true },
                     { titulo: 'Ocupación', celda: m => porcentaje(m.pct_ocupacion), numerica: true },
                     { titulo: 'Sin usar', celda: m => numero(m.ociosos), numerica: true },
                   ]} />
          )}
        </Panel>
      </div>
    </section>
  )
}
