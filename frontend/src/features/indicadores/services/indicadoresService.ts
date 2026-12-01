import { abrirFlujo, api } from '../../../api/apiClient';
import type {
  EstadisticasAfiliados,
  EstadisticasAgenda,
  EstadisticasCitas,
  FiltrosIndicadores,
} from '../types';

/** Query string de los filtros que aplican a citas y agenda (afiliados no se filtra por periodo). */
function consulta(f: FiltrosIndicadores): string {
  const qs = new URLSearchParams({ desde: f.desde, hasta: f.hasta });
  if (f.especialidadId) qs.set('especialidad_id', f.especialidadId);
  if (f.sedeId) qs.set('sede_id', f.sedeId);
  return qs.toString();
}

export function getEstadisticasCitas(f: FiltrosIndicadores): Promise<EstadisticasCitas> {
  return api.get<EstadisticasCitas>(`/api/admin/estadisticas/citas?${consulta(f)}`);
}

export function getEstadisticasAgenda(f: FiltrosIndicadores): Promise<EstadisticasAgenda> {
  return api.get<EstadisticasAgenda>(`/api/admin/estadisticas/agenda?${consulta(f)}`);
}

export function getEstadisticasAfiliados(): Promise<EstadisticasAfiliados> {
  return api.get<EstadisticasAfiliados>('/api/admin/estadisticas/afiliados');
}

// ── Tiempo real ─────────────────────────────────────────────────────────────

export interface EventoSSE {
  evento: string;
  datos: unknown;
}

/**
 * Lee un flujo SSE y entrega cada evento completo. Termina cuando el servidor
 * cierra (evento "fin" a los 5 min) o cuando se aborta `signal`.
 * Formato SSE: líneas "event:" / "data:", eventos separados por una línea en
 * blanco; las líneas que empiezan con ":" son comentarios (latidos).
 */
export async function escucharCambios(
  signal: AbortSignal,
  alRecibir: (evento: EventoSSE) => void,
): Promise<void> {
  const lector = await abrirFlujo('/api/admin/estadisticas/stream', signal);
  const decodificador = new TextDecoder();
  let pendiente = '';
  for (;;) {
    const { value, done } = await lector.read();
    if (done) return;
    pendiente += decodificador.decode(value, { stream: true }).replace(/\r\n/g, '\n');
    let fin: number;
    while ((fin = pendiente.indexOf('\n\n')) >= 0) {
      const bloque = pendiente.slice(0, fin);
      pendiente = pendiente.slice(fin + 2);
      const evento = interpretarBloque(bloque);
      if (evento) alRecibir(evento);
    }
  }
}

/** Un bloque SSE → evento, o null si es solo un comentario/latido. */
export function interpretarBloque(bloque: string): EventoSSE | null {
  let evento = 'message';
  const datos: string[] = [];
  for (const linea of bloque.split('\n')) {
    if (!linea || linea.startsWith(':')) continue;
    const separador = linea.indexOf(':');
    const campo = separador < 0 ? linea : linea.slice(0, separador);
    const valor = separador < 0 ? '' : linea.slice(separador + 1).replace(/^ /, '');
    if (campo === 'event') evento = valor;
    else if (campo === 'data') datos.push(valor);
  }
  if (!datos.length) return null;
  const texto = datos.join('\n');
  try {
    return { evento, datos: JSON.parse(texto) };
  } catch {
    return { evento, datos: texto };
  }
}
