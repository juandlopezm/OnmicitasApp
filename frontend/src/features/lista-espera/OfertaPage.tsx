import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { CalendarCheck2, Clock, Loader2, MapPin, Stethoscope, XCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { ApiError } from '../../api/apiClient'
import { formatearFecha, formatearHora } from '../../utils/dateUtils'
import { aceptarOferta, rechazarOferta, verOferta } from './services/listaEsperaService'
import type { CupoAceptado, OfertaPublica } from './types'

/** vence_en llega en UTC sin zona: se interpreta como UTC. */
function instanteUtc(iso: string): number {
  return Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`)
}

function cuentaRegresiva(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const min = Math.floor(total / 60)
  const seg = total % 60
  return `${min}:${String(seg).padStart(2, '0')}`
}

type Vista =
  | { tipo: 'cargando' }
  | { tipo: 'invalida'; mensaje: string }
  | { tipo: 'oferta'; oferta: OfertaPublica }
  | { tipo: 'aceptada'; cupo: CupoAceptado }
  | { tipo: 'cerrada'; titulo: string; mensaje: string }

const CERRADAS: Record<string, { titulo: string; mensaje: string }> = {
  rechazada: { titulo: 'Oferta rechazada', mensaje: 'Liberamos el cupo para otra persona. Sigues en la lista de espera.' },
  vencida: { titulo: 'La oferta venció', mensaje: 'Sigues en la lista de espera: te avisaremos con el próximo cupo.' },
  anulada: { titulo: 'Este cupo ya no está disponible', mensaje: 'Otra persona lo tomó primero. Te avisaremos con el próximo cupo.' },
}

/**
 * Página pública de una oferta de la lista de espera (ADR-0002). El token del
 * enlace es la credencial: no pide iniciar sesión y solo muestra datos mínimos.
 */
export function OfertaPage() {
  const { token = '' } = useParams()
  const [vista, setVista] = useState<Vista>({ tipo: 'cargando' })
  const [ahora, setAhora] = useState(() => Date.now())
  const [enviando, setEnviando] = useState<'aceptar' | 'rechazar' | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    verOferta(token)
      .then(oferta => {
        if (oferta.estado === 'pendiente') setVista({ tipo: 'oferta', oferta })
        else if (oferta.estado === 'aceptada' && oferta.cita_id) {
          setVista({ tipo: 'aceptada', cupo: { cita_id: oferta.cita_id, fecha: oferta.fecha,
            hora_inicio: oferta.hora_inicio, medico: oferta.medico, sede: oferta.sede } })
        } else setVista({ tipo: 'cerrada', ...CERRADAS[oferta.estado] ?? CERRADAS.anulada })
      })
      .catch((e: Error) => setVista({ tipo: 'invalida', mensaje: e.message }))
  }, [token])

  // Cuenta regresiva mientras la oferta está abierta
  const pendiente = vista.tipo === 'oferta'
  useEffect(() => {
    if (!pendiente) return
    const id = setInterval(() => setAhora(Date.now()), 1000)
    return () => clearInterval(id)
  }, [pendiente])

  async function responder(accion: 'aceptar' | 'rechazar') {
    setEnviando(accion)
    setError('')
    try {
      if (accion === 'aceptar') setVista({ tipo: 'aceptada', cupo: await aceptarOferta(token) })
      else {
        await rechazarOferta(token)
        setVista({ tipo: 'cerrada', ...CERRADAS.rechazada })
      }
    } catch (e) {
      // 409: el cupo ya no está (otro lo tomó / venció) → el mensaje del servidor lo explica
      if (e instanceof ApiError && e.status === 409) setVista({ tipo: 'cerrada', titulo: 'No fue posible', mensaje: e.message })
      else setError((e as Error).message)
    } finally {
      setEnviando(null)
    }
  }

  return (
    <div className="min-h-screen bg-muted/30 flex items-start sm:items-center justify-center px-4 py-10">
      <main className="w-full max-w-md rounded-xl border bg-card p-6 flex flex-col gap-5">
        <p className="text-sm font-semibold text-primary">OmniCitas</p>
        {vista.tipo === 'cargando' && (
          <p className="text-sm text-muted-foreground flex items-center gap-2">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Cargando la oferta…
          </p>
        )}

        {vista.tipo === 'invalida' && (
          <Mensaje icono={<XCircle className="size-6 text-destructive" />} titulo="Enlace no válido" texto={vista.mensaje} />
        )}

        {vista.tipo === 'cerrada' && (
          <Mensaje icono={<Clock className="size-6 text-muted-foreground" />} titulo={vista.titulo} texto={vista.mensaje} />
        )}

        {vista.tipo === 'aceptada' && (
          <>
            <Mensaje icono={<CalendarCheck2 className="size-6 text-success" />} titulo="¡Cupo confirmado!"
                     texto="Tu cita quedó agendada. Te enviamos la confirmación." />
            <Detalle fecha={vista.cupo.fecha} hora={vista.cupo.hora_inicio} medico={vista.cupo.medico}
                     sede={vista.cupo.sede} />
            <Button asChild variant="outline"><Link to="/citas">Ver mis citas</Link></Button>
          </>
        )}

        {vista.tipo === 'oferta' && (() => {
          const restante = instanteUtc(vista.oferta.vence_en) - ahora
          if (restante <= 0) {
            return <Mensaje icono={<Clock className="size-6 text-muted-foreground" />}
                            titulo={CERRADAS.vencida.titulo} texto={CERRADAS.vencida.mensaje} />
          }
          return (
            <>
              <div>
                <h1 className="text-xl font-bold">Hola {vista.oferta.paciente}, se liberó un cupo</h1>
                <p className="text-sm text-muted-foreground mt-1">
                  {vista.oferta.especialidad}. Se ofreció a varias personas: lo obtiene quien confirme primero.
                </p>
              </div>
              <Detalle fecha={vista.oferta.fecha} hora={vista.oferta.hora_inicio} medico={vista.oferta.medico}
                       sede={vista.oferta.sede} />
              <p className="text-sm flex items-center gap-2" role="timer" aria-live="off">
                <Clock className="size-4 text-muted-foreground" aria-hidden />
                Responde en <strong className="tabular-nums">{cuentaRegresiva(restante)}</strong>
              </p>
              {error && <p className="text-sm text-destructive bg-destructive/10 rounded-md px-3 py-2">{error}</p>}
              <div className="flex flex-col sm:flex-row gap-2">
                <Button className="flex-1" onClick={() => responder('aceptar')} disabled={!!enviando}>
                  {enviando === 'aceptar' && <Loader2 className="size-4 mr-1.5 animate-spin" aria-hidden />}
                  Tomar este cupo
                </Button>
                <Button variant="outline" className="flex-1" onClick={() => responder('rechazar')} disabled={!!enviando}>
                  {enviando === 'rechazar' && <Loader2 className="size-4 mr-1.5 animate-spin" aria-hidden />}
                  No me sirve
                </Button>
              </div>
            </>
          )
        })()}
      </main>
    </div>
  )
}

function Mensaje({ icono, titulo, texto }: { icono: React.ReactNode; titulo: string; texto: string }) {
  return (
    <div className="flex items-start gap-3" role="status">
      <span aria-hidden>{icono}</span>
      <div>
        <h1 className="text-lg font-semibold">{titulo}</h1>
        <p className="text-sm text-muted-foreground mt-1">{texto}</p>
      </div>
    </div>
  )
}

function Detalle({ fecha, hora, medico, sede }: { fecha: string; hora: string; medico: string | null; sede: string | null }) {
  return (
    <dl className="rounded-lg border divide-y text-sm">
      <div className="flex items-center gap-2 px-3 py-2">
        <Clock className="size-4 text-muted-foreground" aria-hidden />
        <dt className="sr-only">Fecha y hora</dt>
        <dd>{formatearFecha(fecha)} · {formatearHora(hora)}</dd>
      </div>
      {medico && (
        <div className="flex items-center gap-2 px-3 py-2">
          <Stethoscope className="size-4 text-muted-foreground" aria-hidden />
          <dt className="sr-only">Médico</dt>
          <dd>{medico}</dd>
        </div>
      )}
      {sede && (
        <div className="flex items-center gap-2 px-3 py-2">
          <MapPin className="size-4 text-muted-foreground" aria-hidden />
          <dt className="sr-only">Sede</dt>
          <dd>{sede}</dd>
        </div>
      )}
    </dl>
  )
}
