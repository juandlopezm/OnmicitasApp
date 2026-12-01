import { mesCorto, numero, porcentaje } from '../formato'
import type { Bloque, EstadisticasAfiliados, EstadisticasCitas, GrupoSimple } from '../types'
import { GraficoColumnas } from './GraficoColumnas'
import { ListaBarras } from './ListaBarras'
import { Medidor } from './Medidor'
import { Panel } from './Panel'

const filas = (grupos: GrupoSimple[]) => grupos.map(g => ({ clave: g.clave, nombre: g.nombre, valor: g.total }))

interface Props {
  afiliados: Bloque<EstadisticasAfiliados>
  citas: Bloque<EstadisticasCitas>
}

export function SeccionPacientes({ afiliados, citas }: Props) {
  const a = afiliados.datos
  const c = citas.datos
  const sinAfiliados = !!a && a.activos === 0
  return (
    <section className="flex flex-col gap-3" aria-labelledby="titulo-pacientes">
      <h2 id="titulo-pacientes" className="text-base font-semibold">Pacientes y afiliados</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <Panel titulo="Citas por edad del paciente" subtitulo="Edad el día de la cita · % inasistencia"
               error={citas.error} vacio={!!c && c.resumen.total === 0}>
          {c && (
            <ListaBarras etiqueta="Citas por edad del paciente" filas={c.por_edad.map(g => ({
              clave: g.clave, nombre: g.nombre, valor: g.total,
              detalle: g.pct_inasistencia == null ? undefined : `${porcentaje(g.pct_inasistencia)} inasist.`,
            }))} />
          )}
        </Panel>

        <Panel titulo="Afiliados activos por edad" subtitulo="Edad a hoy" error={afiliados.error} vacio={sinAfiliados}>
          {a && <ListaBarras etiqueta="Afiliados activos por edad" filas={filas(a.por_edad)} />}
        </Panel>

        <Panel titulo="Género y tipo de afiliado" subtitulo="Afiliados activos" error={afiliados.error} vacio={sinAfiliados}>
          {a && (
            <div className="flex flex-col gap-5">
              <ListaBarras etiqueta="Afiliados por género" filas={filas(a.por_genero)} />
              <ListaBarras etiqueta="Afiliados por tipo" filas={filas(a.por_tipo)} />
            </div>
          )}
        </Panel>

        <Panel titulo="Ciudades con más afiliados" subtitulo="Las 10 primeras, afiliados activos"
               error={afiliados.error} vacio={sinAfiliados}>
          {a && <ListaBarras etiqueta="Afiliados por ciudad" filas={filas(a.por_ciudad)} />}
        </Panel>

        <Panel titulo="Cobertura de contacto"
               subtitulo="Los avisos y recordatorios solo llegan a quien tiene el dato registrado"
               error={afiliados.error} vacio={sinAfiliados}>
          {a && (
            <div className="flex flex-col gap-4">
              <Medidor etiqueta="Con correo" pct={a.cobertura.pct_correo}
                       detalle={`${numero(a.cobertura.con_correo)} de ${numero(a.cobertura.activos)} activos`} />
              <Medidor etiqueta="Con teléfono" pct={a.cobertura.pct_telefono}
                       detalle={`${numero(a.cobertura.con_telefono)} de ${numero(a.cobertura.activos)} activos`} />
            </div>
          )}
        </Panel>

        <Panel titulo="Nuevos afiliados por mes" subtitulo="Últimos 12 meses (no depende del periodo elegido)"
               error={afiliados.error}>
          {a && (
            <GraficoColumnas etiqueta="Nuevos afiliados por mes" datos={a.nuevos_por_mes} claveX="mes"
                             formatoX={mesCorto} series={[{ clave: 'total', nombre: 'Altas', color: 'var(--chart-serie)' }]} />
          )}
        </Panel>
      </div>
    </section>
  )
}
