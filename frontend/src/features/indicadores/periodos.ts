import { fechaEnColombia } from '../../utils/dateUtils'

export type Preset = 'mes_actual' | 'mes_anterior' | 'ultimos_30' | 'ultimos_90' | 'anio' | 'personalizado'

export const PRESETS: { valor: Preset; nombre: string }[] = [
  { valor: 'mes_actual', nombre: 'Este mes' },
  { valor: 'mes_anterior', nombre: 'Mes anterior' },
  { valor: 'ultimos_30', nombre: 'Últimos 30 días' },
  { valor: 'ultimos_90', nombre: 'Últimos 90 días' },
  { valor: 'anio', nombre: 'Este año' },
  { valor: 'personalizado', nombre: 'Personalizado' },
]

const iso = (d: Date) => d.toISOString().slice(0, 10)

/**
 * [desde, hasta] de un preset, contando "hoy" en hora de Colombia como el
 * backend. Las cuentas se hacen en UTC sobre fechas puras (sin horas), así el
 * resultado no depende de la zona horaria del navegador.
 */
export function rangoDe(preset: Exclude<Preset, 'personalizado'>, ahora = new Date()): [string, string] {
  const [a, m, d] = fechaEnColombia(ahora).split('-').map(Number)
  const dia = (anio: number, mes: number, n: number) => new Date(Date.UTC(anio, mes - 1, n))
  switch (preset) {
    case 'mes_actual':
      return [iso(dia(a, m, 1)), iso(dia(a, m + 1, 0))]
    case 'mes_anterior':
      return [iso(dia(a, m - 1, 1)), iso(dia(a, m, 0))]
    case 'ultimos_30':
      return [iso(dia(a, m, d - 29)), iso(dia(a, m, d))]
    case 'ultimos_90':
      return [iso(dia(a, m, d - 89)), iso(dia(a, m, d))]
    case 'anio':
      return [iso(dia(a, 1, 1)), iso(dia(a, 12, 31))]
  }
}
