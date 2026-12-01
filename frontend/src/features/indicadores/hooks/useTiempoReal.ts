import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../../../api/apiClient'
import { escucharCambios } from '../services/indicadoresService'
import type { EstadoTiempoReal } from '../types'

const ESPERA_MAXIMA_MS = 30_000

function esperar(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise(resolve => {
    const id = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => { clearTimeout(id); resolve() }, { once: true })
  })
}

/**
 * Mantiene abierta la conexión SSE del dashboard y llama a `alCambiar` cuando
 * el servidor avisa que cambió una cita.
 *
 * - El servidor cierra cada 5 min ("fin"): se reconecta de inmediato y Kong
 *   vuelve a validar el token.
 * - Si falla, reintenta con espera creciente (1 s, 2 s, 4 s… hasta 30 s).
 *   Tras 3 fallos seguidos el estado pasa a "sin_tiempo_real" (la pantalla
 *   sigue con el refresco periódico) pero se sigue intentando.
 * - 401/403: no se insiste (la sesión venció; apiClient ya la cierra).
 */
export function useTiempoReal(alCambiar: () => void): EstadoTiempoReal {
  const [estado, setEstado] = useState<EstadoTiempoReal>('conectando')
  const alCambiarRef = useRef(alCambiar)

  useEffect(() => { alCambiarRef.current = alCambiar }, [alCambiar])

  useEffect(() => {
    const control = new AbortController()
    let fallos = 0

    async function mantenerConexion() {
      while (!control.signal.aborted) {
        try {
          await escucharCambios(control.signal, ({ evento }) => {
            if (evento === 'conectado') { fallos = 0; setEstado('en_vivo') }
            else if (evento === 'cambio') alCambiarRef.current()
          })
          if (!control.signal.aborted) setEstado('reconectando')  // cierre normal: renovar
        } catch (error) {
          if (control.signal.aborted) return
          if (error instanceof ApiError && (error.isUnauthorized || error.isForbidden)) {
            setEstado('sin_tiempo_real')
            return
          }
          fallos += 1
          setEstado(fallos >= 3 ? 'sin_tiempo_real' : 'reconectando')
          await esperar(Math.min(ESPERA_MAXIMA_MS, 1000 * 2 ** (fallos - 1)), control.signal)
        }
      }
    }

    void mantenerConexion()
    return () => control.abort()
  }, [])

  return estado
}
