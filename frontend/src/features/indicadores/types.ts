/**
 * Contrato de los endpoints del dashboard (ADR-0001), espejo de los modelos
 * Pydantic de cada servicio (schemas_estadisticas.py). Se conservan los nombres
 * de la API (snake_case): el dashboard solo lee y mapear decenas de campos a mano
 * sería una fuente de errores sin beneficio.
 *
 * Porcentajes en null = no hay base para calcularlos (se muestra "—", no 0 %).
 */

// ── appointment-service: GET /api/admin/estadisticas/citas ──────────────────

export interface Grupo {
  clave: string;
  nombre: string;
  total: number;
  completadas: number;
  no_asistio: number;
  canceladas: number;
  pct_inasistencia: number | null;
}

export interface EstadisticasCitas {
  periodo: { desde: string; hasta: string; especialidad_id: number | null; sede_id: number | null };
  resumen: {
    total: number;
    pacientes_distintos: number;
    por_estado: Record<string, number>;
    pct_atendidas: number | null;
    pct_inasistencia: number | null;
    pct_cancelacion: number | null;
    oportunidad_promedio_dias: number | null;
    reagendamientos: number;
    pasadas_sin_resolver: number;
  };
  por_mes: { mes: string; total: number; completadas: number; no_asistio: number; canceladas: number }[];
  por_especialidad: Grupo[];
  por_sede: Grupo[];
  por_medico: Grupo[];
  por_canal: Grupo[];
  por_tipo_paciente: Grupo[];
  por_edad: Grupo[];
  /** dia: 0 = lunes … 6 = domingo */
  demanda_dia_hora: { dia: number; hora: number; total: number }[];
  cancelacion_anticipacion: Grupo[];
  efecto_recordatorio: {
    con_recordatorio_resueltas: number;
    con_recordatorio_pct_inasistencia: number | null;
    sin_recordatorio_resueltas: number;
    sin_recordatorio_pct_inasistencia: number | null;
  };
  inasistencia_repetida: { paciente_id: number; nombre: string; inasistencias: number }[];
  pacientes_con_cita_ultimos_6_meses: number;
}

// ── user-service: GET /api/admin/estadisticas/afiliados ─────────────────────

export interface GrupoSimple {
  clave: string;
  nombre: string;
  total: number;
}

export interface EstadisticasAfiliados {
  total: number;
  activos: number;
  por_estado: GrupoSimple[];
  por_tipo: GrupoSimple[];
  por_genero: GrupoSimple[];
  por_edad: GrupoSimple[];
  por_ciudad: GrupoSimple[];
  nuevos_por_mes: { mes: string; total: number }[];
  cobertura: {
    activos: number;
    con_correo: number;
    con_telefono: number;
    con_ambos: number;
    pct_correo: number | null;
    pct_telefono: number | null;
  };
}

// ── medical-service: GET /api/admin/estadisticas/agenda ─────────────────────

export interface EstadisticasAgenda {
  periodo: { desde: string; hasta: string; especialidad_id: number | null; sede_id: number | null };
  ocupacion: {
    disponibles: number;
    ocupados: number;
    bloqueados: number;
    pct_ocupacion: number | null;
    ociosos: number;
  };
  por_medico: {
    medico_id: number;
    nombre: string;
    especialidad: string;
    ofrecidos: number;
    ocupados: number;
    ociosos: number;
    pct_ocupacion: number | null;
  }[];
  por_dia: { fecha: string; disponibles: number; ocupados: number }[];
  proximo_cupo: {
    especialidad_id: number;
    especialidad: string;
    fecha: string | null;
    hora: string | null;
    dias_espera: number | null;
  }[];
}

// ── Filtros y estado de la pantalla ─────────────────────────────────────────

export interface FiltrosIndicadores {
  desde: string;          // YYYY-MM-DD
  hasta: string;
  especialidadId: string; // "" = todas
  sedeId: string;         // "" = todas
}

/** Cada bloque se carga por separado: si un servicio falla, los demás se muestran. */
export interface Bloque<T> {
  datos: T | null;
  error: string | null;
}

export type EstadoTiempoReal = 'conectando' | 'en_vivo' | 'reconectando' | 'sin_tiempo_real';
