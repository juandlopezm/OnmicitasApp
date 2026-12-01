import { numero } from '../formato'

export interface FilaBarra {
  clave: string
  nombre: string
  valor: number
  /** Texto secundario a la derecha (p. ej. "33 % inasistencia"). */
  detalle?: string
}

interface ListaBarrasProps {
  filas: FilaBarra[]
  /** Formato del valor; por defecto número entero. */
  formato?: (valor: number) => string
  /** Escala fija (p. ej. 100 para porcentajes); por defecto, el valor máximo. */
  maximo?: number
  etiqueta: string
}

/**
 * Barras horizontales de una sola serie, una por categoría, en el orden recibido
 * (ranking, o el orden natural como los rangos de edad). Un solo color: la
 * longitud ya dice la magnitud. Cada fila es legible sin color (nombre + cifra)
 * y lleva el detalle en el tooltip.
 */
export function ListaBarras({ filas, formato = numero, maximo, etiqueta }: ListaBarrasProps) {
  const tope = maximo ?? Math.max(1, ...filas.map(f => f.valor))
  return (
    <ul className="flex flex-col gap-2.5" aria-label={etiqueta}>
      {filas.map(fila => {
        const ancho = tope > 0 ? Math.max(0, Math.min(100, (fila.valor / tope) * 100)) : 0
        const texto = `${fila.nombre}: ${formato(fila.valor)}${fila.detalle ? ` · ${fila.detalle}` : ''}`
        return (
          <li key={fila.clave} className="group grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3"
              title={texto} aria-label={texto}>
            <span className="text-xs text-muted-foreground truncate">{fila.nombre}</span>
            <span className="h-2.5" aria-hidden>
              <span
                className="block h-full rounded-r-[4px] transition-[width,opacity] duration-300 group-hover:opacity-80"
                style={{ width: `${ancho}%`, minWidth: fila.valor > 0 ? 2 : 0, background: 'var(--chart-serie)' }}
              />
            </span>
            <span className="text-xs tabular-nums text-right whitespace-nowrap">
              <span className="font-medium">{formato(fila.valor)}</span>
              {fila.detalle && <span className="text-muted-foreground ml-2">{fila.detalle}</span>}
            </span>
          </li>
        )
      })}
    </ul>
  )
}
