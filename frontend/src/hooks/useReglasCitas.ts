import { useEffect, useState } from 'react'
import {
  getReglasCitas,
  REGLAS_POR_DEFECTO,
  type ReglasCitas,
} from '../features/gestion-citas/services/reglasService'

/** Reglas de citas del backend (.env); mientras cargan, los valores por defecto. */
export function useReglasCitas(): ReglasCitas {
  const [reglas, setReglas] = useState<ReglasCitas>(REGLAS_POR_DEFECTO)

  useEffect(() => {
    let activo = true
    getReglasCitas().then(r => { if (activo) setReglas(r) })
    return () => { activo = false }
  }, [])

  return reglas
}
