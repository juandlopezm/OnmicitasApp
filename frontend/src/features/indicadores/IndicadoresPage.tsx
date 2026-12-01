import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, Loader2, RefreshCw } from 'lucide-react'
import { AdminNavbar } from '../../layout/AdminNavbar'
import { Button } from '@/components/ui/button'
import { EstadoTiempoReal } from './components/EstadoTiempoReal'
import { FiltrosIndicadores } from './components/FiltrosIndicadores'
import { SeccionAgenda } from './components/SeccionAgenda'
import { SeccionCitas } from './components/SeccionCitas'
import { SeccionDemanda } from './components/SeccionDemanda'
import { SeccionPacientes } from './components/SeccionPacientes'
import { TarjetaIndicador } from './components/TarjetaIndicador'
import { decimal, diaCorto, numero, porcentaje } from './formato'
import { useIndicadores } from './hooks/useIndicadores'
import { rangoDe } from './periodos'
import type { FiltrosIndicadores as Filtros } from './types'

function filtrosIniciales(): Filtros {
  const [desde, hasta] = rangoDe('mes_actual')
  return { desde, hasta, especialidadId: '', sedeId: '' }
}

/**
 * Dashboard de indicadores (ADR-0001). Definiciones de cada cifra en
 * docs/adr/0001-dashboard-de-indicadores.md.
 */
export function IndicadoresPage() {
  const [filtros, setFiltros] = useState<Filtros>(filtrosIniciales)
  const { citas, afiliados, agenda, cargando, actualizadoEn, tiempoReal, recargar } = useIndicadores(filtros)

  const r = citas.datos?.resumen
  const o = agenda.datos?.ocupacion
  const a = afiliados.datos
  const primeraCarga = cargando && !actualizadoEn
  const sinCita6m = a && citas.datos
    ? Math.max(0, a.activos - citas.datos.pacientes_con_cita_ultimos_6_meses)
    : null

  return (
    <div className="min-h-screen bg-muted/30">
      <AdminNavbar />
      <main className="max-w-7xl mx-auto px-4 py-6 sm:py-8 flex flex-col gap-6">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold">Indicadores</h1>
            <p className="text-sm text-muted-foreground mt-0.5">
              {diaCorto(filtros.desde)} – {diaCorto(filtros.hasta)}
              {actualizadoEn && ` · actualizado ${actualizadoEn.toLocaleTimeString('es-CO')}`}
            </p>
          </div>
          <div className="flex items-center gap-4">
            <EstadoTiempoReal estado={tiempoReal} />
            <Button variant="outline" size="sm" onClick={recargar} disabled={cargando}>
              {cargando
                ? <Loader2 className="size-3.5 mr-1.5 animate-spin" aria-hidden />
                : <RefreshCw className="size-3.5 mr-1.5" aria-hidden />}
              Actualizar
            </Button>
          </div>
        </header>

        <FiltrosIndicadores filtros={filtros} onCambiar={setFiltros} />

        {r && r.pasadas_sin_resolver > 0 && (
          <div role="note" className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-sm">
            <AlertTriangle className="size-4 mt-0.5 shrink-0 text-warning" aria-hidden />
            <p>
              <strong>{numero(r.pasadas_sin_resolver)} citas ya pasaron y siguen sin marcar</strong> como atendidas
              o «no asistió». Los porcentajes de atención e inasistencia solo cuentan las citas marcadas.{' '}
              <Link to="/admin/citas" className="underline underline-offset-2 font-medium">Ir a citas</Link>
            </p>
          </div>
        )}

        <section aria-label="Resumen" className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <TarjetaIndicador etiqueta="Citas del periodo" cargando={primeraCarga}
                            valor={r ? numero(r.total) : '—'}
                            detalle={r && `${numero(r.pacientes_distintos)} pacientes`} />
          <TarjetaIndicador etiqueta="Atendidas" cargando={primeraCarga}
                            valor={porcentaje(r?.pct_atendidas)} detalle="de las citas ya resueltas" />
          <TarjetaIndicador etiqueta="Inasistencia" cargando={primeraCarga}
                            valor={porcentaje(r?.pct_inasistencia)} detalle="no asistió / resueltas" />
          <TarjetaIndicador etiqueta="Cancelación" cargando={primeraCarga}
                            valor={porcentaje(r?.pct_cancelacion)}
                            detalle={r && `${numero(r.reagendamientos)} reagendamientos`} />
          <TarjetaIndicador etiqueta="Oportunidad promedio" cargando={primeraCarga}
                            valor={decimal(r?.oportunidad_promedio_dias, ' días')}
                            detalle="entre agendar y la fecha de la cita" />
          <TarjetaIndicador etiqueta="Ocupación de la agenda" cargando={primeraCarga}
                            valor={porcentaje(o?.pct_ocupacion)}
                            detalle={o && `${numero(o.ocupados)} de ${numero(o.ocupados + o.disponibles)} horarios`} />
          <TarjetaIndicador etiqueta="Afiliados activos" cargando={primeraCarga}
                            valor={a ? numero(a.activos) : '—'} detalle={a && `${numero(a.total)} registrados`} />
          <TarjetaIndicador etiqueta="Activos sin cita en 6 meses" cargando={primeraCarga}
                            valor={sinCita6m == null ? '—' : numero(sinCita6m)}
                            detalle="aprox.: activos − pacientes con cita" />
        </section>

        <SeccionCitas citas={citas} />
        <SeccionDemanda citas={citas} />
        <SeccionAgenda agenda={agenda} />
        <SeccionPacientes afiliados={afiliados} citas={citas} />
      </main>
    </div>
  )
}
