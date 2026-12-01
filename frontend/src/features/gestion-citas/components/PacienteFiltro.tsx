/**
 * PacienteFiltro — Selector reutilizable para filtrar citas por paciente.
 *
 * Opciones generadas automáticamente:
 *   - "Todos"    (value = '')    → sin filtro
 *   - "Mis citas" (value = 'yo') → citas del propio afiliado (sin beneficiario)
 *   - Una entrada por cada beneficiario (value = beneficiario.id)
 *
 * Si no hay beneficiarios el componente no se renderiza (retorna null).
 *
 * Uso:
 *   <PacienteFiltro
 *     beneficiarios={beneficiarios}
 *     value={filtro}
 *     onChange={setFiltro}
 *   />
 *
 * Para aplicar el filtro sobre un array de citas: filtrarCitasPorPaciente (./filtroPaciente).
 */

import type { Afiliado } from '../../../types'
import { Select, SelectItem } from '@/components/ui/select'
import { Users } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { FiltroPaciente } from './filtroPaciente'

interface Props {
  beneficiarios: Afiliado[]
  value: FiltroPaciente
  onChange: (v: FiltroPaciente) => void
  className?: string
}

// ── Componente ─────────────────────────────────────────────────────────────

export function PacienteFiltro({ beneficiarios, value, onChange, className }: Props) {
  if (beneficiarios.length === 0) return null

  return (
    <div className={cn('flex items-center gap-2', className)}>
      <Users className="size-4 text-muted-foreground shrink-0" />
      <label className="text-sm text-muted-foreground shrink-0">Paciente:</label>
      <Select
        value={value}
        onChange={e => onChange(e.target.value as FiltroPaciente)}
        className="text-sm"
      >
        <SelectItem value="">Todos</SelectItem>
        <SelectItem value="yo">Mis citas</SelectItem>
        {beneficiarios.map(b => (
          <SelectItem key={b.id} value={b.id}>
            {b.nombres} {b.apellidos}
          </SelectItem>
        ))}
      </Select>
    </div>
  )
}
