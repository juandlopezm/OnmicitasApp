import { DIAS_CORTOS, numero } from '../formato'

const DIAS_LARGOS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
const NIVELES = 5

interface MapaCalorProps {
  /** dia: 0 = lunes … 6 = domingo */
  celdas: { dia: number; hora: number; total: number }[]
}

/**
 * Demanda por día y hora. Magnitud → rampa de UN tono (claro = poco, oscuro =
 * mucho); cero = celda vacía. Es una <table>: el lector de pantalla recorre las
 * cifras, y cada celda tiene tooltip con el valor exacto.
 */
export function MapaCalor({ celdas }: MapaCalorProps) {
  const conteo = new Map(celdas.map(c => [`${c.dia}-${c.hora}`, c.total]))
  const horas = celdas.map(c => c.hora)
  const desde = horas.length ? Math.min(...horas) : 7
  const hasta = horas.length ? Math.max(...horas) : 17
  const columnas = Array.from({ length: hasta - desde + 1 }, (_, i) => desde + i)
  const maximo = Math.max(1, ...celdas.map(c => c.total))

  const color = (total: number) =>
    total === 0 ? 'var(--muted)' : `var(--chart-calor-${Math.max(1, Math.ceil((total / maximo) * NIVELES))})`

  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto">
        <table className="border-separate border-spacing-[2px] text-[11px]">
          <caption className="sr-only">Citas por día de la semana y hora de inicio</caption>
          <thead>
            <tr>
              <th scope="col" className="w-8" />
              {columnas.map(h => (
                <th key={h} scope="col" className="font-normal text-muted-foreground w-7 text-center">
                  {h % 2 === 0 ? `${h}h` : ''}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {DIAS_CORTOS.map((dia, d) => (
              <tr key={dia}>
                <th scope="row" className="font-normal text-muted-foreground text-left pr-1">{dia}</th>
                {columnas.map(h => {
                  const total = conteo.get(`${d}-${h}`) ?? 0
                  const texto = `${DIAS_LARGOS[d]} ${h}:00 · ${numero(total)} cita${total === 1 ? '' : 's'}`
                  return (
                    <td key={h} title={texto} aria-label={texto}
                        className="h-6 w-7 rounded-[4px] hover:outline hover:outline-2 hover:outline-foreground/40"
                        style={{ background: color(total) }} />
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center gap-2 text-xs text-muted-foreground" aria-hidden>
        <span>Menos</span>
        {Array.from({ length: NIVELES }, (_, i) => (
          <span key={i} className="size-3 rounded-[3px]" style={{ background: `var(--chart-calor-${i + 1})` }} />
        ))}
        <span>Más</span>
        <span className="ml-auto">Máximo: {numero(maximo)} citas en una hora</span>
      </div>
    </div>
  )
}
