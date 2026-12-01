import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { numero } from '../formato'

export interface Serie {
  clave: string
  nombre: string
  /** Token de color (var(--chart-serie) / var(--chart-contexto)). */
  color: string
}

interface GraficoColumnasProps {
  datos: Record<string, string | number>[]
  claveX: string
  series: Serie[]
  formatoX?: (valor: string) => string
  /** Apila las series (p. ej. ocupados + libres = capacidad del día). */
  apilado?: boolean
  alto?: number
  etiqueta: string
}

/**
 * Columnas por periodo. Una serie = sin leyenda (el título la nombra); dos o más
 * = leyenda arriba. Columnas finas (máx. 24 px), extremo redondeado, rejilla
 * horizontal de una línea y tooltip al pasar el mouse.
 */
export function GraficoColumnas({
  datos, claveX, series, formatoX = v => v, apilado = false, alto = 220, etiqueta,
}: GraficoColumnasProps) {
  return (
    <figure className="flex flex-col gap-2 m-0" aria-label={etiqueta}>
      {series.length > 1 && (
        <figcaption className="flex flex-wrap gap-4 text-xs text-muted-foreground">
          {series.map(s => (
            <span key={s.clave} className="inline-flex items-center gap-1.5">
              <span className="size-2.5 rounded-[3px]" style={{ background: s.color }} aria-hidden />
              {s.nombre}
            </span>
          ))}
        </figcaption>
      )}
      {/* El alto incluye la franja del eje X: sin scroll interno */}
      <div style={{ height: alto }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={datos} margin={{ top: 8, right: 4, bottom: 0, left: -12 }} barCategoryGap="28%">
            <CartesianGrid vertical={false} stroke="var(--chart-rejilla)" strokeWidth={1} />
            <XAxis
              dataKey={claveX}
              tickFormatter={formatoX}
              tickLine={false}
              axisLine={{ stroke: 'var(--chart-eje)' }}
              tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }}
              interval="preserveStartEnd"
              minTickGap={8}
            />
            <YAxis
              allowDecimals={false}
              tickFormatter={v => numero(Number(v))}
              tickLine={false}
              axisLine={false}
              tick={{ fontSize: 11, fill: 'var(--muted-foreground)' }}
              width={44}
            />
            <Tooltip
              cursor={{ fill: 'var(--muted)', opacity: 0.6 }}
              content={({ active, payload, label }) => (
                <ContenidoTooltip active={active} payload={payload} label={label} series={series} formatoX={formatoX} />
              )}
            />
            {series.map((s, i) => {
              const esLaDeArriba = !apilado || i === series.length - 1
              return (
                <Bar
                  key={s.clave}
                  dataKey={s.clave}
                  name={s.nombre}
                  fill={s.color}
                  stackId={apilado ? 'pila' : undefined}
                  maxBarSize={24}
                  radius={esLaDeArriba ? [4, 4, 0, 0] : 0}
                  // Separación de 2 px con el color de la superficie entre segmentos apilados
                  stroke={apilado ? 'var(--card)' : undefined}
                  strokeWidth={apilado ? 2 : 0}
                  isAnimationActive={false}
                />
              )
            })}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  )
}

/** Solo lo que el tooltip usa de Recharts: si está activo, los valores del punto y su etiqueta. */
interface ContenidoTooltipProps {
  active?: boolean
  payload?: ReadonlyArray<{ dataKey?: unknown; value?: unknown }>
  label?: unknown
  series: Serie[]
  formatoX: (v: string) => string
}

function ContenidoTooltip({ active, payload, label, series, formatoX }: ContenidoTooltipProps) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-md">
      <p className="font-medium mb-1">{formatoX(String(label))}</p>
      {series.map(s => {
        const item = payload.find(p => p.dataKey === s.clave)
        return (
          <p key={s.clave} className="flex items-center gap-2 text-muted-foreground">
            <span className="size-2 rounded-[2px]" style={{ background: s.color }} aria-hidden />
            {s.nombre}: <span className="text-foreground font-medium tabular-nums">{numero(Number(item?.value ?? 0))}</span>
          </p>
        )
      })}
    </div>
  )
}
