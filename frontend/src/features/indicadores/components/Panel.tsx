import type { ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'
import { cn } from '@/lib/utils'

interface PanelProps {
  titulo: string
  subtitulo?: string
  /** Error del servicio que alimenta el panel: se muestra en lugar del contenido. */
  error?: string | null
  /** true = cargado pero sin datos en el periodo. */
  vacio?: boolean
  className?: string
  children: ReactNode
}

/** Tarjeta de un indicador: título, estado de error / vacío y contenido. */
export function Panel({ titulo, subtitulo, error, vacio, className, children }: PanelProps) {
  return (
    <section className={cn('rounded-xl border bg-card p-4 sm:p-5 flex flex-col gap-3 min-w-0', className)}>
      <header>
        <h3 className="text-sm font-semibold">{titulo}</h3>
        {subtitulo && <p className="text-xs text-muted-foreground mt-0.5">{subtitulo}</p>}
      </header>
      {error ? (
        <p className="flex items-start gap-2 text-xs text-destructive bg-destructive/10 rounded-md px-3 py-2">
          <AlertTriangle className="size-3.5 mt-0.5 shrink-0" aria-hidden />
          <span>No se pudo cargar: {error}</span>
        </p>
      ) : vacio ? (
        <p className="text-sm text-muted-foreground italic py-6 text-center">Sin datos en el periodo.</p>
      ) : (
        children
      )}
    </section>
  )
}
