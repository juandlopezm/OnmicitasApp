import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getEstadisticasAfiliados,
  getEstadisticasAgenda,
  getEstadisticasCitas,
} from '../services/indicadoresService'
import type {
  Bloque,
  EstadisticasAfiliados,
  EstadisticasAgenda,
  EstadisticasCitas,
  EstadoTiempoReal,
  FiltrosIndicadores,
} from '../types'
import { useTiempoReal } from './useTiempoReal'

/** Mínimo entre recargas disparadas por cambios: en hora pico no se recalcula en cada cita. */
const INTERVALO_MINIMO_MS = 5_000
/** Refresco periódico cuando no hay tiempo real (y para afiliados/horarios, que no avisan). */
const REFRESCO_RESPALDO_MS = 60_000

const VACIO = { datos: null, error: null }

function resultado<T>(r: PromiseSettledResult<T>): Bloque<T> {
  return r.status === 'fulfilled'
    ? { datos: r.value, error: null }
    : { datos: null, error: (r.reason as Error)?.message ?? 'No se pudo cargar' }
}

export interface Indicadores {
  citas: Bloque<EstadisticasCitas>
  afiliados: Bloque<EstadisticasAfiliados>
  agenda: Bloque<EstadisticasAgenda>
  cargando: boolean
  actualizadoEn: Date | null
  tiempoReal: EstadoTiempoReal
  recargar: () => void
}

export function useIndicadores(filtros: FiltrosIndicadores): Indicadores {
  const [citas, setCitas] = useState<Bloque<EstadisticasCitas>>(VACIO)
  const [afiliados, setAfiliados] = useState<Bloque<EstadisticasAfiliados>>(VACIO)
  const [agenda, setAgenda] = useState<Bloque<EstadisticasAgenda>>(VACIO)
  const [actualizadoEn, setActualizadoEn] = useState<Date | null>(null)
  // Filtros con los que se calcularon los datos en pantalla: "cargando" se deriva
  // de que no coincidan con los actuales (sin setState síncrono dentro de un efecto)
  const [cargadoCon, setCargadoCon] = useState<FiltrosIndicadores | null>(null)
  const [recargaManual, setRecargaManual] = useState(false)

  const filtrosRef = useRef(filtros)
  const solicitud = useRef(0)            // descarta respuestas de una carga anterior
  const ultimaCarga = useRef(0)
  const programada = useRef<ReturnType<typeof setTimeout> | null>(null)

  /**
   * Pide los tres bloques y los aplica cuando llegan (el estado se actualiza en
   * el .then, como respuesta del servidor, no dentro del cuerpo de un efecto).
   */
  const cargar = useCallback((f: FiltrosIndicadores) => {
    const id = ++solicitud.current
    ultimaCarga.current = Date.now()
    // Cada servicio por separado: si uno falla, los demás se muestran
    void Promise.allSettled([
      getEstadisticasCitas(f), getEstadisticasAfiliados(), getEstadisticasAgenda(f),
    ]).then(([c, af, ag]) => {
      if (id !== solicitud.current) return  // llegó tarde: ya hay una carga más nueva
      setCitas(resultado(c))
      setAfiliados(resultado(af))
      setAgenda(resultado(ag))
      setActualizadoEn(new Date())
      setCargadoCon(f)
      setRecargaManual(false)
    })
  }, [])

  /**
   * Recarga silenciosa (sin indicador: los datos se reemplazan en su lugar), como
   * mucho una vez cada INTERVALO_MINIMO_MS: junta avisos seguidos.
   */
  const solicitarRecarga = useCallback(() => {
    if (programada.current) return
    const espera = Math.max(0, ultimaCarga.current + INTERVALO_MINIMO_MS - Date.now())
    programada.current = setTimeout(() => {
      programada.current = null
      cargar(filtrosRef.current)
    }, espera)
  }, [cargar])

  // Filtros nuevos → carga inmediata
  useEffect(() => {
    filtrosRef.current = filtros
    cargar(filtros)
  }, [filtros, cargar])

  /** Botón "Actualizar": muestra el indicador de carga. */
  const recargar = useCallback(() => {
    setRecargaManual(true)
    cargar(filtrosRef.current)
  }, [cargar])

  const tiempoReal = useTiempoReal(solicitarRecarga)

  // Respaldo periódico, y al volver a la pestaña
  useEffect(() => {
    const intervalo = setInterval(solicitarRecarga, REFRESCO_RESPALDO_MS)
    const alVolver = () => { if (document.visibilityState === 'visible') solicitarRecarga() }
    document.addEventListener('visibilitychange', alVolver)
    return () => {
      clearInterval(intervalo)
      document.removeEventListener('visibilitychange', alVolver)
      if (programada.current) clearTimeout(programada.current)
    }
  }, [solicitarRecarga])

  const cargando = cargadoCon !== filtros || recargaManual
  return { citas, afiliados, agenda, cargando, actualizadoEn, tiempoReal, recargar }
}
