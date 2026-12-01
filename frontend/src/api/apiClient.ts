/**
 * OmniCitas — HTTP clients
 *
 * El frontend solo conoce UNA dirección: VITE_API_URL (Nginx).
 * No sabe nada de microservicios, puertos internos ni API Gateway.
 *
 * Dos conectores disponibles:
 *   api      — HTTP/REST  (todos los endpoints /api/*)
 *   graphql  — GraphQL/HTTP (endpoint /graphql vía Strawberry)
 */

import { expirarSesion, tokenDe, type TipoSesion } from "./session";

const BASE_URL = import.meta.env.VITE_API_URL ?? "https://localhost";

type HttpMethod = "GET" | "POST" | "PUT" | "DELETE" | "PATCH";

interface RequestOptions {
  method?: HttpMethod;
  body?: unknown;
  token?: string | null;
}

// ── Error HTTP nombrado ───────────────────────────────────────────────────────

/**
 * Tabla de códigos HTTP → { nombre, descripción para el usuario }.
 *
 * Regla de visualización:
 *   4xx → se muestra el `detail` del servidor si existe (más específico),
 *          o el `message` genérico de esta tabla como fallback.
 *   5xx → siempre se muestra el `message` genérico (errores de servidor
 *          no son accionables por el usuario y pueden exponer información).
 *   Red → error de conexión antes de llegar al servidor.
 */
const HTTP_ERRORS: Record<number, { name: string; message: string }> = {
  400: { name: "Solicitud inválida",              message: "Los datos enviados no son válidos." },
  401: { name: "No autorizado",                   message: "Debes iniciar sesión para continuar." },
  403: { name: "Acceso denegado",                 message: "No tienes permisos para realizar esta acción." },
  404: { name: "No encontrado",                   message: "El recurso solicitado no existe." },
  408: { name: "Tiempo de espera agotado",        message: "La solicitud tardó demasiado. Intenta de nuevo." },
  409: { name: "Conflicto",                       message: "Ya existe un registro con esos datos." },
  422: { name: "Datos inválidos",                 message: "Verifica los campos e intenta de nuevo." },
  429: { name: "Demasiadas solicitudes",          message: "Has superado el límite de intentos. Espera un momento antes de continuar." },
  500: { name: "Error del servidor",              message: "El servicio no está disponible en este momento. Intenta más tarde." },
  502: { name: "Servicio no disponible",          message: "El servicio está temporalmente fuera de línea. Intenta en unos minutos." },
  503: { name: "En mantenimiento",                message: "El servicio está en mantenimiento. Volveremos pronto." },
  504: { name: "Tiempo de espera del servidor",   message: "El servidor tardó demasiado en responder. Intenta de nuevo." },
};

const FALLBACK_ERROR = {
  name: "Error inesperado",
  message: "Ocurrió un error inesperado. Por favor intenta de nuevo.",
};

/**
 * ApiError — error enriquecido con código HTTP, nombre legible y mensaje al usuario.
 *
 * Uso en componentes:
 *   catch (err) {
 *     if (err instanceof ApiError) {
 *       // err.label   → "401 — No autorizado"
 *       // err.message → texto para mostrar al usuario
 *       // err.status  → número HTTP
 *     }
 *   }
 */
export class ApiError extends Error {
  readonly status: number;
  readonly statusName: string;

  constructor(status: number, statusName: string, userMessage: string) {
    super(userMessage);
    this.status = status;
    this.statusName = statusName;
    this.name = "ApiError";
  }

  /** Etiqueta legible: "500 — Error del servidor" */
  get label(): string {
    return `${this.status} — ${this.statusName}`;
  }

  /** true si el error es de autenticación */
  get isUnauthorized(): boolean { return this.status === 401; }

  /** true si el error es de permisos */
  get isForbidden(): boolean { return this.status === 403; }

  /** true si es un error de servidor (5xx) */
  get isServerError(): boolean { return this.status >= 500; }

  /** true si se superó el rate limit */
  get isRateLimited(): boolean { return this.status === 429; }
}

/**
 * Texto del error que devolvió el servidor. Los servicios responden "detail" como
 * texto; si llegara la lista por defecto de FastAPI ([{msg, loc, ...}]), se unen
 * sus mensajes para no mostrar "[object Object]".
 */
function detalleServidor(data: unknown): string | undefined {
  const cuerpo = data as { detail?: unknown; message?: unknown; error?: unknown } | null;
  const valor = cuerpo?.detail ?? cuerpo?.message ?? cuerpo?.error;
  if (typeof valor === "string") return valor;
  if (Array.isArray(valor)) {
    const mensajes = valor
      .map(e => (typeof e === "object" && e && "msg" in e ? String((e as { msg: unknown }).msg) : String(e)))
      .filter(Boolean);
    return mensajes.length ? mensajes.join("; ") : undefined;
  }
  return undefined;
}

function buildApiError(status: number, serverDetail?: string): ApiError {
  const entry = HTTP_ERRORS[status] ?? FALLBACK_ERROR;
  // 4xx: preferir el detail del servidor (más específico para el usuario).
  // 5xx: ignorar el detail del servidor (puede ser técnico o sensible).
  const userMessage = status < 500 && serverDetail
    ? serverDetail
    : entry.message;
  return new ApiError(status, entry.name, userMessage);
}

// Rutas donde un 401 significa "credenciales incorrectas", no "sesión vencida"
const RUTAS_SIN_SESION = ["/api/auth/login", "/api/auth/register", "/api/admin/auth/login"];

/**
 * Token guardado que corresponde a la ruta. Las rutas /api/admin/* usan solo el
 * token de admin (antes, con ambas sesiones abiertas, se enviaba el de afiliado
 * y el panel de admin recibía 403). El resto usa el de afiliado y, si no hay,
 * el de admin (catálogos públicos que también consulta el panel).
 */
function getStoredToken(path: string): { token: string | null; tipo: TipoSesion | null } {
  if (path.startsWith("/api/admin/")) {
    const admin = tokenDe("admin");
    return { token: admin, tipo: admin ? "admin" : null };
  }
  const afiliado = tokenDe("afiliado");
  if (afiliado) return { token: afiliado, tipo: "afiliado" };
  const admin = tokenDe("admin");
  return { token: admin, tipo: admin ? "admin" : null };
}

/** Un 401 con un token guardado = sesión vencida o revocada: se cierra y la app va al login. */
function manejarNoAutorizado(path: string, status: number, tipo: TipoSesion | null): void {
  if (status === 401 && tipo && !RUTAS_SIN_SESION.includes(path)) {
    expirarSesion(tipo);
  }
}

// ── Conector HTTP/REST ────────────────────────────────────────────────────────

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return (await requestConHeaders<T>(path, options)).data;
}

/** Igual que request(), pero también devuelve los headers de la respuesta. */
async function requestConHeaders<T>(
  path: string,
  options: RequestOptions = {},
): Promise<{ data: T; headers: Headers }> {
  const { method = "GET", body, token } = options;

  // Token explícito (p. ej. logout) → no se asocia a ninguna sesión guardada
  const guardado = token !== undefined ? { token, tipo: null } : getStoredToken(path);
  const authToken = guardado.token;

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };

  if (authToken) {
    headers["Authorization"] = `Bearer ${authToken}`;
  }

  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    // Error de red: el servidor no responde (DNS, conexión rechazada, etc.)
    throw new ApiError(
      503,
      "Sin conexión",
      "No se pudo conectar con el servidor. Verifica tu conexión a internet.",
    );
  }

  const data = await res.json().catch(() => ({}));

  if (!res.ok) {
    manejarNoAutorizado(path, res.status, guardado.tipo);
    throw buildApiError(res.status, detalleServidor(data));
  }

  return { data: data as T, headers: res.headers };
}

/**
 * Abre un flujo Server-Sent Events con la misma autenticación que el resto de
 * peticiones. Se usa fetch y no EventSource porque EventSource no envía la
 * cabecera Authorization (y poner el token en la URL lo deja en los logs).
 * Devuelve el lector del cuerpo; `signal` lo cierra.
 */
export async function abrirFlujo(
  path: string,
  signal: AbortSignal,
): Promise<ReadableStreamDefaultReader<Uint8Array>> {
  const guardado = getStoredToken(path);
  const headers: Record<string, string> = { Accept: "text/event-stream" };
  if (guardado.token) headers["Authorization"] = `Bearer ${guardado.token}`;

  const res = await fetch(`${BASE_URL}${path}`, { headers, signal, cache: "no-store" });
  if (!res.ok || !res.body) {
    manejarNoAutorizado(path, res.status, guardado.tipo);
    const data = await res.json().catch(() => ({}));
    throw buildApiError(res.status, detalleServidor(data));
  }
  return res.body.getReader();
}

/** Una página de resultados y el total (header X-Total-Count de las listas paginadas). */
export interface Pagina<T> {
  datos: T[];
  total: number;
}

export const api = {
  get: <T>(path: string, token?: string | null) =>
    request<T>(path, { method: "GET", token }),

  /** GET de una lista paginada: lee el total del header X-Total-Count. */
  getPagina: async <T>(path: string): Promise<Pagina<T>> => {
    const { data, headers } = await requestConHeaders<T[]>(path, { method: "GET" });
    const total = Number(headers.get("X-Total-Count"));
    return { datos: data, total: Number.isFinite(total) && headers.has("X-Total-Count") ? total : data.length };
  },

  post: <T>(path: string, body: unknown, token?: string | null) =>
    request<T>(path, { method: "POST", body, token }),

  put: <T>(path: string, body: unknown, token?: string | null) =>
    request<T>(path, { method: "PUT", body, token }),

  patch: <T>(path: string, body: unknown, token?: string | null) =>
    request<T>(path, { method: "PATCH", body, token }),

  delete: <T>(path: string, token?: string | null) =>
    request<T>(path, { method: "DELETE", token }),
};

// ── Conector GraphQL/HTTP ─────────────────────────────────────────────────────

export interface GraphQLResponse<T> {
  data?: T;
  errors?: Array<{ message: string }>;
}

/**
 * Ejecuta una operación GraphQL contra /graphql.
 * El token JWT se inyecta automáticamente — el API Gateway lo valida
 * y añade X-User-Id / X-User-Role al reenviar al citas-service.
 */
export async function graphqlRequest<T>(
  query: string,
  variables?: Record<string, unknown>
): Promise<T> {
  const guardado = getStoredToken("/graphql");

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };

  if (guardado.token) {
    headers["Authorization"] = `Bearer ${guardado.token}`;
  }

  let res: Response;
  try {
    res = await fetch(`${BASE_URL}/graphql`, {
      method: "POST",
      headers,
      body: JSON.stringify({ query, variables }),
    });
  } catch {
    throw new ApiError(
      503,
      "Sin conexión",
      "No se pudo conectar con el servidor. Verifica tu conexión a internet.",
    );
  }

  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    manejarNoAutorizado("/graphql", res.status, guardado.tipo);
    throw buildApiError(res.status, detalleServidor(data));
  }

  const json: GraphQLResponse<T> = await res.json();

  if (json.errors?.length) {
    throw new ApiError(422, "Error de consulta", json.errors[0].message);
  }

  if (!json.data) {
    throw new ApiError(500, "Error del servidor", HTTP_ERRORS[500].message);
  }

  return json.data;
}
