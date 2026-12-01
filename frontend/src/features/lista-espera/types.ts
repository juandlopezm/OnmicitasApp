/**
 * Contratos de la lista de espera (ADR-0002), espejo de
 * services/appointment-service/src/schemas_lista_espera.py.
 */

export type EstadoSolicitud = 'activa' | 'atendida' | 'cancelada' | 'vencida' | 'cerrada'
export type EstadoOferta = 'pendiente' | 'aceptada' | 'rechazada' | 'vencida' | 'anulada'
export type Prioridad = 0 | 1 | 2

export interface Solicitud {
  id: number
  afiliado_id: number
  beneficiario_id: number | null
  paciente_nombre: string | null
  especialidad_id: number
  especialidad_nombre: string | null
  medico_id: number | null
  medico_nombre: string | null
  sede_id: number | null
  sede_nombre: string | null
  desde: string
  hasta: string
  prioridad: Prioridad
  estado: EstadoSolicitud
  motivo_cierre: string | null
  cita_id: number | null
  creado_por: 'paciente' | 'admin'
  creado_en: string | null
}

export interface NuevaSolicitud {
  especialidad_id: number
  beneficiario_id?: number
  medico_id?: number
  sede_id?: number
  desde: string
  hasta: string
}

export interface OfertaResumen {
  id: number
  horario_id: number
  estado: EstadoOferta
  fecha: string
  hora_inicio: string
  medico_nombre: string | null
  sede_nombre: string | null
  enviada_en: string
  vence_en: string
  respondida_en: string | null
  cita_id: number | null
}

/** Lo que ve quien abre el enlace: datos del cupo y el primer nombre del paciente. */
export interface OfertaPublica {
  estado: EstadoOferta
  paciente: string
  especialidad: string | null
  medico: string | null
  sede: string | null
  fecha: string
  hora_inicio: string
  vence_en: string // UTC sin zona
  cita_id: number | null
}

export interface CupoAceptado {
  cita_id: number
  fecha: string
  hora_inicio: string
  medico: string | null
  sede: string | null
}

export const NOMBRE_PRIORIDAD: Record<Prioridad, string> = { 0: 'Normal', 1: 'Alta', 2: 'Urgente' }

export const NOMBRE_ESTADO: Record<EstadoSolicitud, string> = {
  activa: 'En espera',
  atendida: 'Cupo asignado',
  cancelada: 'Cancelada',
  vencida: 'Vencida',
  cerrada: 'Cerrada',
}
