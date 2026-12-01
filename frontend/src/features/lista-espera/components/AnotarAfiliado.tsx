import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Select, SelectItem } from '@/components/ui/select'
import { useDebounce } from '../../../hooks/useDebounce'
import { useReglasCitas } from '../../../hooks/useReglasCitas'
import { fechaEnColombia, fechaEnDiasColombia } from '../../../utils/dateUtils'
import { getAfiliadosPagina } from '../../gestion-afiliados/services/afiliadosService'
import type { Afiliado, Especialidad } from '../../../types'
import { anotarAfiliado } from '../services/listaEsperaService'
import { NOMBRE_PRIORIDAD, type Prioridad } from '../types'

const campo = 'h-9 rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring'

interface Props {
  especialidades: Especialidad[]
  onListo: () => void
}

/**
 * El administrador anota a un afiliado. Si elige a un beneficiario, se envía su
 * titular como afiliado (es quien recibe el aviso) y él como beneficiario.
 */
export function AnotarAfiliado({ especialidades, onListo }: Props) {
  const { listaEsperaDiasMaximos } = useReglasCitas()
  const hoy = fechaEnColombia(new Date())

  const [busqueda, setBusqueda] = useState('')
  const termino = useDebounce(busqueda)
  const [resultados, setResultados] = useState<Afiliado[]>([])
  const [paciente, setPaciente] = useState<Afiliado | null>(null)
  const [especialidadId, setEspecialidadId] = useState('')
  const [prioridad, setPrioridad] = useState<Prioridad>(0)
  const [desde, setDesde] = useState(hoy)
  const [hasta, setHasta] = useState(() => fechaEnDiasColombia(Math.min(14, listaEsperaDiasMaximos)))
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (termino.trim().length < 2) return
    let vigente = true
    getAfiliadosPagina({ pagina: 1, limite: 5, busqueda: termino })
      .then(({ afiliados }) => { if (vigente) setResultados(afiliados.filter(a => a.estado === 'activo')) })
      .catch(() => { if (vigente) setResultados([]) })
    return () => { vigente = false }
  }, [termino])
  const visibles = termino.trim().length < 2 ? [] : resultados

  async function anotar() {
    if (!paciente || !especialidadId) return
    setEnviando(true)
    setError('')
    const esBeneficiario = paciente.tipo === 'beneficiario' && paciente.cotizanteId
    try {
      await anotarAfiliado({
        afiliado_id: Number(esBeneficiario ? paciente.cotizanteId : paciente.id),
        beneficiario_id: esBeneficiario ? Number(paciente.id) : undefined,
        especialidad_id: Number(especialidadId),
        prioridad,
        desde,
        hasta,
      })
      onListo()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <section className="rounded-xl border bg-card p-4 flex flex-col gap-3" aria-label="Anotar afiliado en la lista de espera">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1 text-xs text-muted-foreground relative">
          <label htmlFor="buscar-afiliado">Afiliado</label>
          {paciente ? (
            <div className="flex items-center gap-2 h-9">
              <span className="text-sm text-foreground font-medium">
                {paciente.nombres} {paciente.apellidos} · {paciente.numeroDocumento}
              </span>
              <Button size="sm" variant="ghost" onClick={() => setPaciente(null)}>Cambiar</Button>
            </div>
          ) : (
            <>
              <input id="buscar-afiliado" className={`${campo} w-64`} placeholder="Nombre o documento"
                     value={busqueda} onChange={e => setBusqueda(e.target.value)} autoComplete="off" />
              {visibles.length > 0 && (
                <ul className="absolute top-full mt-1 z-10 w-64 rounded-md border bg-popover shadow-md text-sm text-foreground">
                  {visibles.map(a => (
                    <li key={a.id}>
                      <button type="button" className="w-full text-left px-3 py-2 hover:bg-muted"
                              onClick={() => { setPaciente(a); setBusqueda('') }}>
                        {a.nombres} {a.apellidos}
                        <span className="block text-xs text-muted-foreground">
                          {a.numeroDocumento} · {a.tipo === 'beneficiario' ? 'Beneficiario' : 'Cotizante'}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Especialidad
          <Select value={especialidadId} className="w-48" onChange={e => setEspecialidadId(e.target.value)}>
            <SelectItem value="">Elegir…</SelectItem>
            {especialidades.map(e => <SelectItem key={e.id} value={e.id}>{e.nombre}</SelectItem>)}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Prioridad
          <Select value={String(prioridad)} className="w-28"
                  onChange={e => setPrioridad(Number(e.target.value) as Prioridad)}>
            {Object.entries(NOMBRE_PRIORIDAD).map(([v, n]) => <SelectItem key={v} value={v}>{n}</SelectItem>)}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Desde
          <input type="date" className={campo} value={desde} min={hoy} max={hasta}
                 onChange={e => e.target.value && setDesde(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Hasta
          <input type="date" className={campo} value={hasta} min={desde}
                 max={fechaEnDiasColombia(listaEsperaDiasMaximos)}
                 onChange={e => e.target.value && setHasta(e.target.value)} />
        </label>
        <Button size="sm" onClick={anotar} disabled={!paciente || !especialidadId || enviando}>
          {enviando && <Loader2 className="size-3.5 mr-1.5 animate-spin" aria-hidden />}
          Anotar
        </Button>
      </div>
      {error && <p className="text-sm text-destructive bg-destructive/10 rounded-md px-3 py-2">{error}</p>}
    </section>
  )
}
