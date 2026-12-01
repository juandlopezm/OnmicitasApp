import { api } from '../../../api/apiClient';

/**
 * Reglas de citas configuradas en el .env del backend (GET /api/citas/reglas).
 * El backend las aplica siempre; aquí solo se usan para que la interfaz
 * (botones, avisos, selectores de fecha) muestre lo mismo que se va a aceptar.
 */
export interface ReglasCitas {
  anticipacionMinimaHoras: number;
  diasMaximosAgendar: number;
  diasMaximosReagendar: number;
  /** Lista de espera: hasta cuántos días adelante puede pedir el paciente. */
  listaEsperaDiasMaximos: number;
}

/** Valores usados mientras carga o si el endpoint no responde (los de siempre). */
export const REGLAS_POR_DEFECTO: ReglasCitas = {
  anticipacionMinimaHoras: 24,
  diasMaximosAgendar: 30,
  diasMaximosReagendar: 7,
  listaEsperaDiasMaximos: 60,
};

let cache: Promise<ReglasCitas> | null = null;

/** Una sola petición por carga de la app; si falla, se reintenta en el próximo uso. */
export function getReglasCitas(): Promise<ReglasCitas> {
  if (!cache) {
    cache = api
      .get<{
        anticipacion_minima_horas: number;
        dias_maximos_agendar: number;
        dias_maximos_reagendar: number;
        lista_espera_dias_maximos: number;
      }>('/api/citas/reglas')
      .then(r => ({
        anticipacionMinimaHoras: r.anticipacion_minima_horas,
        diasMaximosAgendar: r.dias_maximos_agendar,
        diasMaximosReagendar: r.dias_maximos_reagendar,
        listaEsperaDiasMaximos: r.lista_espera_dias_maximos,
      }))
      .catch(() => {
        cache = null;
        return REGLAS_POR_DEFECTO;
      });
  }
  return cache;
}

/** "24 h", "1.5 h" — para los avisos de la interfaz. */
export function textoHoras(horas: number): string {
  return `${Number.isInteger(horas) ? horas : horas.toFixed(1).replace(/\.0$/, '')} h`;
}
