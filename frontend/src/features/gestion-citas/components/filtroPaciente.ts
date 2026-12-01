import type { Cita } from '../../../types'

/**
 * Filtro de citas por paciente (lo usa PacienteFiltro y quien filtra listas).
 * En su propio archivo, sin componentes: la recarga en caliente de Vite solo
 * funciona en archivos que exportan únicamente componentes.
 */
export type FiltroPaciente = '' | 'yo' | string  // '' todos | 'yo' propio | id beneficiario

export function filtrarCitasPorPaciente(citas: Cita[], filtro: FiltroPaciente): Cita[] {
  if (!filtro) return citas
  if (filtro === 'yo') return citas.filter(c => !c.beneficiarioId)
  return citas.filter(c => c.beneficiarioId === filtro)
}
