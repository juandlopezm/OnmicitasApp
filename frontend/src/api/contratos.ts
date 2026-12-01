/**
 * Respuestas del backend tal como llegan (snake_case), un solo lugar por recurso.
 * Espejo de los to_dict() de cada modelo: si el backend cambia un campo, se
 * cambia aquí y TypeScript señala cada uso afectado.
 *
 * Los servicios de cada feature las convierten a sus tipos de la interfaz.
 */

// ── medical-service ───────────────────────────────────────────────────────────

/** models/medico.py — `jornadas` solo en el detalle (GET /api/medicos/{id}). */
export interface ApiMedico {
  id: number;
  nombres: string;
  apellidos: string;
  registro_medico: string | null;
  especialidad_id: number;
  especialidad_nombre: string | null;
  activo: boolean;
  jornadas?: ApiJornada[];
}

/** models/jornada_medico.py — dia_semana: 0 = lunes … 6 = domingo. */
export interface ApiJornada {
  id: number;
  medico_id: number;
  sede_id: number;
  dia_semana: number;
  hora_inicio: string; // "HH:MM:SS"
  hora_fin: string;
  duracion_cita_min: number;
}

/** models/sede.py */
export interface ApiSede {
  id: number;
  nombre: string;
  ciudad: string | null;
  direccion: string | null;
  activa: boolean;
  hora_apertura: string | null;
  hora_cierre: string | null;
}

/** models/especialidad.py */
export interface ApiEspecialidad {
  id: number;
  nombre: string;
  descripcion: string | null;
  activa: boolean;
  duracion_min: number;
  modalidad: 'presencial' | 'telemedicina' | 'ambas'; // schemas.Modalidad
}

/** models/horario.py */
export interface ApiHorario {
  id: number;
  medico_id: number;
  sede_id: number;
  fecha: string; // "YYYY-MM-DD"
  hora_inicio: string;
  hora_fin: string;
  estado: 'disponible' | 'ocupado' | 'bloqueado';
}

/** models/dia_no_habil.py */
export interface ApiDiaNoHabil {
  id: number;
  fecha: string;
  descripcion: string | null;
}

// ── appointment-service ───────────────────────────────────────────────────────

/** models/cita.py (campos que usa el frontend). */
export interface ApiCita {
  id: number;
  afiliado_id: number;
  beneficiario_id: number | null;
  paciente_nombre: string | null;
  medico_id: number;
  medico_nombre: string;
  especialidad_id: number;
  especialidad_nombre: string;
  sede_id: number;
  sede_nombre: string;
  horario_id: number;
  fecha: string;
  hora_inicio: string;
  hora_fin: string; // columna obligatoria (nullable=False)
  estado: string;
  canal: string;
}
