import { porcentaje } from '../formato'

interface MedidorProps {
  etiqueta: string
  pct: number | null
  detalle?: string
}

/** Una proporción contra su total: relleno en el color de serie sobre una pista de la misma rampa. */
export function Medidor({ etiqueta, pct, detalle }: MedidorProps) {
  const valor = pct ?? 0
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-xs text-muted-foreground">{etiqueta}</span>
        <span className="text-sm font-semibold tabular-nums">{porcentaje(pct)}</span>
      </div>
      <div
        className="h-2 rounded-full overflow-hidden"
        style={{ background: 'var(--chart-pista)' }}
        role="meter"
        aria-label={etiqueta}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? undefined}
        aria-valuetext={porcentaje(pct)}
      >
        <div className="h-full rounded-full transition-[width] duration-300"
             style={{ width: `${Math.min(100, Math.max(0, valor))}%`, background: 'var(--chart-serie)' }} />
      </div>
      {detalle && <span className="text-xs text-muted-foreground">{detalle}</span>}
    </div>
  )
}
