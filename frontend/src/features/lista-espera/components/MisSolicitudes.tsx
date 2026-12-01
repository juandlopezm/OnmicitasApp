import { useEffect, useState } from 'react'
import { Hourglass, Loader2 } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatearFecha } from '../../../utils/dateUtils'
import { misSolicitudes, salirDeLaLista } from '../services/listaEsperaService'
import { NOMBRE_ESTADO, type Solicitud } from '../types'

const RECIENTES = 3

function preferencias(s: Solicitud): string {
  const partes = [s.medico_nombre && `con ${s.medico_nombre}`, s.sede_nombre && `en ${s.sede_nombre}`].filter(Boolean)
  return partes.length ? ` · ${partes.join(' ')}` : ''
}

/**
 * Solicitudes del paciente en la lista de espera (ADR-0002): las activas con la
 * opción de salir, y las últimas cerradas con su resultado. Si nunca se anotó,
 * no se muestra nada.
 */
export function MisSolicitudes() {
  const [solicitudes, setSolicitudes] = useState<Solicitud[] | null>(null)
  const [saliendo, setSaliendo] = useState<number | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    misSolicitudes().then(setSolicitudes).catch(() => setSolicitudes([]))
  }, [])

  async function salir(id: number) {
    setSaliendo(id)
    setError('')
    try {
      const actualizada = await salirDeLaLista(id)
      setSolicitudes(prev => prev?.map(s => (s.id === id ? actualizada : s)) ?? null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaliendo(null)
    }
  }

  if (!solicitudes?.length) return null
  const activas = solicitudes.filter(s => s.estado === 'activa')
  const cerradas = solicitudes.filter(s => s.estado !== 'activa').slice(0, RECIENTES)

  return (
    <section className="rounded-xl border bg-card p-4 flex flex-col gap-3" aria-labelledby="titulo-espera">
      <h2 id="titulo-espera" className="text-sm font-semibold flex items-center gap-2">
        <Hourglass className="size-4" aria-hidden />
        Lista de espera
      </h2>
      {error && <p className="text-sm text-destructive bg-destructive/10 rounded-md px-3 py-2">{error}</p>}
      <ul className="flex flex-col divide-y">
        {[...activas, ...cerradas].map(s => (
          <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
            <div className="min-w-0">
              <p className="text-sm font-medium">
                {s.especialidad_nombre}
                <span className="font-normal text-muted-foreground">{preferencias(s)}</span>
              </p>
              <p className="text-xs text-muted-foreground">
                {s.paciente_nombre} · del {formatearFecha(s.desde)} al {formatearFecha(s.hasta)}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant={s.estado === 'activa' ? 'default' : s.estado === 'atendida' ? 'success' : 'secondary'}>
                {NOMBRE_ESTADO[s.estado]}
              </Badge>
              {s.estado === 'activa' && (
                <Button size="sm" variant="ghost" onClick={() => salir(s.id)} disabled={saliendo === s.id}>
                  {saliendo === s.id && <Loader2 className="size-3.5 mr-1 animate-spin" aria-hidden />}
                  Salir de la lista
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}
