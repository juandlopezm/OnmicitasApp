import { api, type Pagina } from '../../../api/apiClient'
import type {
  CupoAceptado, NuevaSolicitud, OfertaPublica, OfertaResumen, Prioridad, Solicitud,
} from '../types'

// ── Paciente ──────────────────────────────────────────────────────────────────

export function anotarme(datos: NuevaSolicitud): Promise<Solicitud> {
  return api.post<Solicitud>('/api/lista-espera', datos)
}

export function misSolicitudes(): Promise<Solicitud[]> {
  return api.get<Solicitud[]>('/api/lista-espera')
}

export function salirDeLaLista(id: number): Promise<Solicitud> {
  return api.delete<Solicitud>(`/api/lista-espera/${id}`)
}

// ── Administración ────────────────────────────────────────────────────────────

export interface FiltrosAdmin {
  estado: string
  especialidadId: string
  busqueda: string
  pagina: number
  limite: number
}

export function listarSolicitudes(f: FiltrosAdmin): Promise<Pagina<Solicitud>> {
  const qs = new URLSearchParams({ pagina: String(f.pagina), limite: String(f.limite) })
  if (f.estado) qs.set('estado', f.estado)
  if (f.especialidadId) qs.set('especialidad_id', f.especialidadId)
  if (f.busqueda.trim()) qs.set('q', f.busqueda.trim())
  return api.getPagina<Solicitud>(`/api/admin/lista-espera?${qs.toString()}`)
}

export function anotarAfiliado(datos: NuevaSolicitud & { afiliado_id: number; prioridad: Prioridad }): Promise<Solicitud> {
  return api.post<Solicitud>('/api/admin/lista-espera', datos)
}

export function cambiarPrioridad(id: number, prioridad: Prioridad): Promise<Solicitud> {
  return api.put<Solicitud>(`/api/admin/lista-espera/${id}/prioridad`, { prioridad })
}

export function retirar(id: number): Promise<Solicitud> {
  return api.delete<Solicitud>(`/api/admin/lista-espera/${id}`)
}

export function historialOfertas(id: number): Promise<OfertaResumen[]> {
  return api.get<OfertaResumen[]>(`/api/admin/lista-espera/${id}/ofertas`)
}

// ── Oferta (pública: el token del enlace es la credencial) ────────────────────

const rutaOferta = (token: string) => `/api/ofertas-cupo/${encodeURIComponent(token)}`

export function verOferta(token: string): Promise<OfertaPublica> {
  return api.get<OfertaPublica>(rutaOferta(token))
}

export function aceptarOferta(token: string): Promise<CupoAceptado> {
  return api.post<CupoAceptado>(`${rutaOferta(token)}/aceptar`, {})
}

export async function rechazarOferta(token: string): Promise<void> {
  await api.post<unknown>(`${rutaOferta(token)}/rechazar`, {})
}
