const NUMERO = new Intl.NumberFormat('es-CO')
const DECIMAL = new Intl.NumberFormat('es-CO', { maximumFractionDigits: 1 })
const MESES_CORTOS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
export const DIAS_CORTOS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']

export function numero(valor: number): string {
  return NUMERO.format(valor)
}

/** null = sin base para calcularlo: "—", nunca "0 %". */
export function porcentaje(valor: number | null | undefined): string {
  return valor == null ? '—' : `${DECIMAL.format(valor)} %`
}

export function decimal(valor: number | null | undefined, sufijo = ''): string {
  return valor == null ? '—' : `${DECIMAL.format(valor)}${sufijo}`
}

/** "2027-03" → "mar 27" */
export function mesCorto(mes: string): string {
  const [anio, m] = mes.split('-')
  return `${MESES_CORTOS[Number(m) - 1]} ${anio.slice(2)}`
}

/** "2027-03-21" → "21 mar" */
export function diaCorto(fecha: string): string {
  const [, m, d] = fecha.split('-')
  return `${Number(d)} ${MESES_CORTOS[Number(m) - 1]}`
}
