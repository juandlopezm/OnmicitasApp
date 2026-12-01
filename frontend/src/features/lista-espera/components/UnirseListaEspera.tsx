import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BellRing, CheckCircle2, Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useReglasCitas } from '../../../hooks/useReglasCitas'
import { fechaEnColombia, fechaEnDiasColombia } from '../../../utils/dateUtils'
import { anotarme } from '../services/listaEsperaService'

const campo = 'h-9 rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring'

interface Props {
  especialidad: { id: string; nombre: string }
  medico?: { id: string; nombre: string }
  beneficiarioId?: string
  pacienteTexto: string
  /** true = la fecha elegida no tiene horarios: la invitación se muestra destacada. */
  destacado: boolean
}

/**
 * Anotarse en la lista de espera desde "Agendar cita" (ADR-0002). Precargado con
 * lo que el paciente ya eligió; el servidor valida todo de nuevo.
 */
export function UnirseListaEspera({ especialidad, medico, beneficiarioId, pacienteTexto, destacado }: Props) {
  const { listaEsperaDiasMaximos } = useReglasCitas()
  const hoy = fechaEnColombia(new Date())
  const maximo = fechaEnDiasColombia(listaEsperaDiasMaximos)

  const [abierto, setAbierto] = useState(false)
  const [desde, setDesde] = useState(hoy)
  const [hasta, setHasta] = useState(() => fechaEnDiasColombia(Math.min(14, listaEsperaDiasMaximos)))
  const [soloEsteMedico, setSoloEsteMedico] = useState(!!medico)
  const [enviando, setEnviando] = useState(false)
  const [error, setError] = useState('')
  const [listo, setListo] = useState(false)

  async function unirme() {
    setEnviando(true)
    setError('')
    try {
      await anotarme({
        especialidad_id: Number(especialidad.id),
        beneficiario_id: beneficiarioId ? Number(beneficiarioId) : undefined,
        medico_id: medico && soloEsteMedico ? Number(medico.id) : undefined,
        desde,
        hasta,
      })
      setListo(true)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setEnviando(false)
    }
  }

  if (listo) {
    return (
      <div role="status" className="flex items-start gap-2 rounded-lg border border-success/40 bg-success/10 px-4 py-3 text-sm">
        <CheckCircle2 className="size-4 mt-0.5 shrink-0 text-success" aria-hidden />
        <p>
          Listo: {pacienteTexto} está en la lista de espera de <strong>{especialidad.nombre}</strong>.
          Te avisaremos con un enlace cuando se libere un cupo. Puedes verla o salir de ella en{' '}
          <Link to="/citas" className="underline underline-offset-2 font-medium">Mis citas</Link>.
        </p>
      </div>
    )
  }

  if (!abierto) {
    return destacado ? (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-muted/40 px-4 py-3">
        <p className="text-sm">¿Ninguna fecha te sirve? Te avisamos apenas se libere un cupo.</p>
        <Button size="sm" variant="outline" onClick={() => setAbierto(true)}>
          <BellRing className="size-3.5 mr-1.5" aria-hidden />
          Avísame si se libera un cupo
        </Button>
      </div>
    ) : (
      <button type="button" onClick={() => setAbierto(true)}
              className="text-sm text-primary underline underline-offset-2 self-start">
        ¿No encuentras horario? Únete a la lista de espera
      </button>
    )
  }

  return (
    <section className={cn('rounded-lg border px-4 py-4 flex flex-col gap-3', destacado && 'bg-muted/40')}
             aria-label="Unirse a la lista de espera">
      <div>
        <h3 className="text-sm font-semibold">Lista de espera · {especialidad.nombre}</h3>
        <p className="text-xs text-muted-foreground mt-0.5">
          Cuando se libere un cupo te llegará un mensaje con un enlace para tomarlo. Se ofrece a varias
          personas a la vez: lo obtiene quien confirme primero.
        </p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Desde
          <input type="date" className={campo} value={desde} min={hoy} max={hasta}
                 onChange={e => e.target.value && setDesde(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Hasta
          <input type="date" className={campo} value={hasta} min={desde} max={maximo}
                 onChange={e => e.target.value && setHasta(e.target.value)} />
        </label>
        {medico && (
          <label className="flex items-center gap-2 text-sm h-9">
            <input type="checkbox" checked={soloEsteMedico} onChange={e => setSoloEsteMedico(e.target.checked)} />
            Solo con {medico.nombre}
          </label>
        )}
      </div>
      {error && <p className="text-sm text-destructive bg-destructive/10 rounded-md px-3 py-2">{error}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={unirme} disabled={enviando || !desde || !hasta}>
          {enviando && <Loader2 className="size-3.5 mr-1.5 animate-spin" aria-hidden />}
          Unirme a la lista de espera
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setAbierto(false)} disabled={enviando}>Cancelar</Button>
      </div>
    </section>
  )
}
