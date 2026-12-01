import type { ReactNode } from 'react'

interface TarjetaIndicadorProps {
  etiqueta: string
  valor: string
  /** Contexto del número: base, periodo o definición corta. */
  detalle?: ReactNode
  cargando?: boolean
}

/** Indicador de un solo número: la cifra es el gráfico (sin barras de una sola columna). */
export function TarjetaIndicador({ etiqueta, valor, detalle, cargando }: TarjetaIndicadorProps) {
  return (
    <div className="rounded-xl border bg-card px-4 py-3 min-w-0">
      <p className="text-xs text-muted-foreground">{etiqueta}</p>
      <p className="text-2xl font-semibold mt-1 truncate" aria-live="polite">
        {cargando ? <span className="inline-block h-7 w-16 rounded bg-muted animate-pulse" /> : valor}
      </p>
      {detalle && <p className="text-xs text-muted-foreground mt-1 truncate">{detalle}</p>}
    </div>
  )
}
