import { Fragment, useEffect, useState } from 'react'
import { ChevronDown, ChevronRight, Loader2, UserPlus } from 'lucide-react'
import { AdminNavbar } from '../../layout/AdminNavbar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select, SelectItem } from '@/components/ui/select'
import { Paginacion } from '@/components/ui/Paginacion'
import { useDebounce } from '../../hooks/useDebounce'
import { formatearFecha, formatearHora } from '../../utils/dateUtils'
import { getEspecialidades } from '../gestion-citas/services/citasService'
import type { Especialidad } from '../../types'
import { AnotarAfiliado } from './components/AnotarAfiliado'
import { cambiarPrioridad, historialOfertas, listarSolicitudes, retirar } from './services/listaEsperaService'
import { NOMBRE_ESTADO, NOMBRE_PRIORIDAD, type OfertaResumen, type Prioridad, type Solicitud } from './types'

const LIMITE = 20
const campo = 'h-9 rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring'
/** "2027-03-20" → "20/03/2027" */
const fechaCorta = (iso: string) => iso.split('-').reverse().join('/')

const ESTADO_OFERTA: Record<string, string> = {
  pendiente: 'Pendiente', aceptada: 'Aceptada', rechazada: 'Rechazada', vencida: 'Vencida', anulada: 'Anulada',
}

/** Administración de la lista de espera (ADR-0002): en el orden en que se atiende. */
export function AdminListaEsperaPage() {
  const [estado, setEstado] = useState('activa')
  const [especialidadId, setEspecialidadId] = useState('')
  const [busqueda, setBusqueda] = useState('')
  const busquedaDiferida = useDebounce(busqueda)
  const [pagina, setPagina] = useState(1)
  const [recarga, setRecarga] = useState(0)

  const [especialidades, setEspecialidades] = useState<Especialidad[]>([])
  const [solicitudes, setSolicitudes] = useState<Solicitud[]>([])
  const [total, setTotal] = useState(0)
  const [cargadoCon, setCargadoCon] = useState('')
  const [error, setError] = useState('')
  const [abierta, setAbierta] = useState<number | null>(null)
  const [ofertas, setOfertas] = useState<Record<number, OfertaResumen[]>>({})
  const [anotando, setAnotando] = useState(false)

  useEffect(() => { getEspecialidades().then(setEspecialidades).catch(() => {}) }, [])

  const consulta = JSON.stringify({ estado, especialidadId, busquedaDiferida, pagina, recarga })
  useEffect(() => {
    listarSolicitudes({ estado, especialidadId, busqueda: busquedaDiferida, pagina, limite: LIMITE })
      .then(({ datos, total }) => { setSolicitudes(datos); setTotal(total); setError(''); setCargadoCon(consulta) })
      .catch((e: Error) => { setError(e.message); setCargadoCon(consulta) })
  }, [consulta, estado, especialidadId, busquedaDiferida, pagina])
  const cargando = cargadoCon !== consulta

  function filtrar(cambio: () => void) {
    cambio()
    setPagina(1)
  }

  async function verOfertas(id: number) {
    if (abierta === id) { setAbierta(null); return }
    setAbierta(id)
    if (!ofertas[id]) {
      const historial = await historialOfertas(id).catch(() => [])
      setOfertas(prev => ({ ...prev, [id]: historial }))
    }
  }

  async function actualizar(accion: Promise<Solicitud>) {
    try {
      const nueva = await accion
      setSolicitudes(prev => prev.map(s => (s.id === nueva.id ? nueva : s)))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div className="min-h-screen bg-muted/30">
      <AdminNavbar />
      <main className="max-w-6xl mx-auto px-4 py-8 flex flex-col gap-5">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold">Lista de espera</h1>
            <p className="text-sm text-muted-foreground mt-0.5">
              Los cupos que se liberan se ofrecen solos, en este orden: prioridad y luego antigüedad.
            </p>
          </div>
          <Button size="sm" onClick={() => setAnotando(a => !a)}>
            <UserPlus className="size-3.5 mr-1.5" aria-hidden />
            Anotar afiliado
          </Button>
        </header>

        {anotando && (
          <AnotarAfiliado especialidades={especialidades}
                          onListo={() => { setAnotando(false); setRecarga(r => r + 1) }} />
        )}

        <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Filtros">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Estado
            <Select value={estado} className="w-40" onChange={e => filtrar(() => setEstado(e.target.value))}>
              <SelectItem value="">Todos</SelectItem>
              {Object.entries(NOMBRE_ESTADO).map(([v, n]) => <SelectItem key={v} value={v}>{n}</SelectItem>)}
            </Select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Especialidad
            <Select value={especialidadId} className="w-48" onChange={e => filtrar(() => setEspecialidadId(e.target.value))}>
              <SelectItem value="">Todas</SelectItem>
              {especialidades.map(e => <SelectItem key={e.id} value={e.id}>{e.nombre}</SelectItem>)}
            </Select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Paciente
            <input className={campo} placeholder="Buscar por nombre" value={busqueda}
                   onChange={e => filtrar(() => setBusqueda(e.target.value))} />
          </label>
          {cargando && <Loader2 className="size-4 animate-spin text-muted-foreground mb-2.5" aria-label="Cargando" />}
        </div>

        {error && <p className="text-sm text-destructive bg-destructive/10 rounded-md px-3 py-2">{error}</p>}

        <div className="rounded-xl border bg-card overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-xs text-muted-foreground">
                <th className="px-3 py-2 font-medium w-8" />
                <th className="px-3 py-2 font-medium">Paciente</th>
                <th className="px-3 py-2 font-medium">Especialidad y preferencias</th>
                <th className="px-3 py-2 font-medium">Rango</th>
                <th className="px-3 py-2 font-medium">Prioridad</th>
                <th className="px-3 py-2 font-medium">Estado</th>
                <th className="px-3 py-2 font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {!cargando && solicitudes.length === 0 && (
                <tr><td colSpan={7} className="px-3 py-8 text-center text-muted-foreground italic">Nadie en la lista con estos filtros.</td></tr>
              )}
              {solicitudes.map(s => (
                <Fragment key={s.id}>
                  <tr>
                    <td className="px-3 py-2">
                      <button type="button" onClick={() => verOfertas(s.id)} aria-expanded={abierta === s.id}
                              aria-label={`Ofertas de ${s.paciente_nombre}`} className="text-muted-foreground">
                        {abierta === s.id ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                      </button>
                    </td>
                    <td className="px-3 py-2">
                      <p className="font-medium">{s.paciente_nombre}</p>
                      <p className="text-xs text-muted-foreground">
                        {s.creado_por === 'admin' ? 'Anotado por admin' : 'Se anotó'} ·{' '}
                        {s.creado_en ? new Date(s.creado_en + 'Z').toLocaleDateString('es-CO') : ''}
                      </p>
                    </td>
                    <td className="px-3 py-2">
                      {s.especialidad_nombre}
                      <p className="text-xs text-muted-foreground">
                        {[s.medico_nombre, s.sede_nombre].filter(Boolean).join(' · ') || 'Cualquier médico y sede'}
                      </p>
                    </td>
                    <td className="px-3 py-2 text-xs whitespace-nowrap">
                      {fechaCorta(s.desde)} – {fechaCorta(s.hasta)}
                    </td>
                    <td className="px-3 py-2">
                      {s.estado === 'activa' ? (
                        <Select value={String(s.prioridad)} className="w-28" aria-label="Prioridad"
                                onChange={e => actualizar(cambiarPrioridad(s.id, Number(e.target.value) as Prioridad))}>
                          {Object.entries(NOMBRE_PRIORIDAD).map(([v, n]) => <SelectItem key={v} value={v}>{n}</SelectItem>)}
                        </Select>
                      ) : NOMBRE_PRIORIDAD[s.prioridad]}
                    </td>
                    <td className="px-3 py-2">
                      <Badge variant={s.estado === 'activa' ? 'default' : s.estado === 'atendida' ? 'success' : 'secondary'}>
                        {NOMBRE_ESTADO[s.estado]}
                      </Badge>
                      {s.motivo_cierre && s.estado !== 'activa' && (
                        <p className="text-xs text-muted-foreground mt-1 max-w-48">{s.motivo_cierre}</p>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {s.estado === 'activa' && (
                        <Button size="sm" variant="ghost" onClick={() => actualizar(retirar(s.id))}>Retirar</Button>
                      )}
                    </td>
                  </tr>
                  {abierta === s.id && (
                    <tr className="bg-muted/30">
                      <td />
                      <td colSpan={6} className="px-3 py-3">
                        <HistorialOfertas ofertas={ofertas[s.id]} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>

        <Paginacion pagina={pagina} limite={LIMITE} total={total} cargando={cargando} onCambiar={setPagina} />
      </main>
    </div>
  )
}

function HistorialOfertas({ ofertas }: { ofertas: OfertaResumen[] | undefined }) {
  if (!ofertas) return <p className="text-xs text-muted-foreground">Cargando ofertas…</p>
  if (!ofertas.length) return <p className="text-xs text-muted-foreground italic">Todavía no se le ha ofrecido ningún cupo.</p>
  return (
    <ul className="flex flex-col gap-1 text-xs">
      {ofertas.map(o => (
        <li key={o.id} className="flex flex-wrap gap-x-3">
          <span className="font-medium">{formatearFecha(o.fecha)} · {formatearHora(o.hora_inicio)}</span>
          <span className="text-muted-foreground">{[o.medico_nombre, o.sede_nombre].filter(Boolean).join(' · ')}</span>
          <span>{ESTADO_OFERTA[o.estado] ?? o.estado}</span>
          <span className="text-muted-foreground">enviada {new Date(o.enviada_en + 'Z').toLocaleString('es-CO')}</span>
        </li>
      ))}
    </ul>
  )
}
