import { useEffect, useState } from 'react'
import { Select, SelectItem } from '@/components/ui/select'
import { getEspecialidades, getSedes } from '../../gestion-citas/services/citasService'
import type { Especialidad, Sede } from '../../../types'
import { PRESETS, rangoDe, type Preset } from '../periodos'
import type { FiltrosIndicadores as Filtros } from '../types'

const campo = 'h-9 rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring'

interface Props {
  filtros: Filtros
  onCambiar: (filtros: Filtros) => void
}

/** Una fila de filtros sobre todas las gráficas: periodo, especialidad y sede. */
export function FiltrosIndicadores({ filtros, onCambiar }: Props) {
  const [preset, setPreset] = useState<Preset>('mes_actual')
  const [especialidades, setEspecialidades] = useState<Especialidad[]>([])
  const [sedes, setSedes] = useState<Sede[]>([])

  useEffect(() => {
    // Catálogos para los filtros; si fallan, los filtros quedan en "Todas"
    getEspecialidades().then(setEspecialidades).catch(() => {})
    getSedes().then(setSedes).catch(() => {})
  }, [])

  function elegirPreset(valor: Preset) {
    setPreset(valor)
    if (valor !== 'personalizado') {
      const [desde, hasta] = rangoDe(valor)
      onCambiar({ ...filtros, desde, hasta })
    }
  }

  function cambiarFecha(campoFecha: 'desde' | 'hasta', valor: string) {
    if (!valor) return
    setPreset('personalizado')
    const siguiente = { ...filtros, [campoFecha]: valor }
    // Mantiene el rango válido: si "desde" pasa a "hasta", se mueven juntos
    if (siguiente.desde > siguiente.hasta) {
      if (campoFecha === 'desde') siguiente.hasta = valor
      else siguiente.desde = valor
    }
    onCambiar(siguiente)
  }

  return (
    <div className="flex flex-wrap items-end gap-3" role="group" aria-label="Filtros de los indicadores">
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        Periodo
        <Select value={preset} onChange={e => elegirPreset(e.target.value as Preset)} className="w-44">
          {PRESETS.map(p => <SelectItem key={p.valor} value={p.valor}>{p.nombre}</SelectItem>)}
        </Select>
      </label>
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        Desde
        <input type="date" className={campo} value={filtros.desde} max={filtros.hasta}
               onChange={e => cambiarFecha('desde', e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        Hasta
        <input type="date" className={campo} value={filtros.hasta} min={filtros.desde}
               onChange={e => cambiarFecha('hasta', e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        Especialidad
        <Select value={filtros.especialidadId} className="w-48"
                onChange={e => onCambiar({ ...filtros, especialidadId: e.target.value })}>
          <SelectItem value="">Todas</SelectItem>
          {especialidades.map(e => <SelectItem key={e.id} value={e.id}>{e.nombre}</SelectItem>)}
        </Select>
      </label>
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        Sede
        <Select value={filtros.sedeId} className="w-44"
                onChange={e => onCambiar({ ...filtros, sedeId: e.target.value })}>
          <SelectItem value="">Todas</SelectItem>
          {sedes.map(s => <SelectItem key={s.id} value={s.id}>{s.nombre}</SelectItem>)}
        </Select>
      </label>
    </div>
  )
}
