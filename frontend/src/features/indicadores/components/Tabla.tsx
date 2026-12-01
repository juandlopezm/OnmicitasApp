import type { ReactNode } from 'react'

export interface Columna<T> {
  titulo: string
  celda: (fila: T) => ReactNode
  /** Columnas numéricas: alineadas a la derecha y con cifras tabulares. */
  numerica?: boolean
}

interface TablaProps<T> {
  filas: T[]
  columnas: Columna<T>[]
  clave: (fila: T) => string | number
  etiqueta: string
  vacio?: string
}

/** Tabla de datos simple: cuando lo que importa es leer la cifra exacta por fila. */
export function Tabla<T>({ filas, columnas, clave, etiqueta, vacio = 'Sin datos.' }: TablaProps<T>) {
  if (!filas.length) return <p className="text-sm text-muted-foreground italic py-4 text-center">{vacio}</p>
  return (
    <div className="overflow-x-auto -mx-1">
      <table className="w-full text-xs" aria-label={etiqueta}>
        <thead>
          <tr className="border-b">
            {columnas.map(c => (
              <th key={c.titulo} scope="col"
                  className={`px-1 py-2 font-medium text-muted-foreground ${c.numerica ? 'text-right' : 'text-left'}`}>
                {c.titulo}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {filas.map(f => (
            <tr key={clave(f)}>
              {columnas.map(c => (
                <td key={c.titulo} className={`px-1 py-2 ${c.numerica ? 'text-right tabular-nums' : ''}`}>
                  {c.celda(f)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
