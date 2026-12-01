import { Radio, RefreshCw, WifiOff } from 'lucide-react'
import type { EstadoTiempoReal as Estado } from '../types'

const ESTADOS: Record<Estado, { texto: string; ayuda: string; icono: typeof Radio; clase: string }> = {
  en_vivo: {
    texto: 'En vivo',
    ayuda: 'Se actualiza solo cuando cambia una cita',
    icono: Radio,
    clase: 'text-success',
  },
  conectando: {
    texto: 'Conectando…',
    ayuda: 'Abriendo la conexión en tiempo real',
    icono: RefreshCw,
    clase: 'text-muted-foreground',
  },
  reconectando: {
    texto: 'Reconectando…',
    ayuda: 'Renovando la conexión en tiempo real',
    icono: RefreshCw,
    clase: 'text-muted-foreground',
  },
  sin_tiempo_real: {
    texto: 'Cada 60 s',
    ayuda: 'Sin conexión en tiempo real: se actualiza cada minuto',
    icono: WifiOff,
    clase: 'text-warning',
  },
}

/** Estado de la actualización automática: icono + texto (nunca solo color). */
export function EstadoTiempoReal({ estado }: { estado: Estado }) {
  const { texto, ayuda, icono: Icono, clase } = ESTADOS[estado]
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium" title={ayuda} role="status">
      <Icono className={`size-3.5 ${clase} ${estado === 'en_vivo' ? 'animate-pulse' : ''}`} aria-hidden />
      <span>{texto}</span>
    </span>
  )
}
