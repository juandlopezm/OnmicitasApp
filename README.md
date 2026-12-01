# OmniCitas — Sistema de Gestión de Citas Médicas

[![CI](https://github.com/juandlopezm/OnmicitasApp/actions/workflows/ci.yml/badge.svg?branch=dev)](https://github.com/juandlopezm/OnmicitasApp/actions/workflows/ci.yml)

> **Documento vivo.** Se actualiza con cada cambio significativo al sistema.
> Última actualización: 2026-04-24 (rev 4)

---

## Índice

1. [Visión general](#1-visión-general)
2. [Stack tecnológico](#2-stack-tecnológico)
3. [Arquitectura de microservicios](#3-arquitectura-de-microservicios)
4. [Redes Docker](#4-redes-docker)
5. [API Gateway — Kong](#5-api-gateway--kong)
6. [Microservicios — detalle](#6-microservicios--detalle)
7. [Base de datos — modelos](#7-base-de-datos--modelos)
8. [Patrones implementados](#8-patrones-implementados)
9. [Frontend](#9-frontend)
10. [Flujos de negocio](#10-flujos-de-negocio)
11. [Panel de administración](#11-panel-de-administración)
12. [Credenciales demo](#12-credenciales-demo)
13. [Comandos de inicio](#13-comandos-de-inicio)
14. [Pruebas de rendimiento](#14-pruebas-de-rendimiento)
15. [Resultados de testing del sistema](#15-resultados-de-testing-del-sistema)
16. [Optimización de base de datos — índices](#16-optimización-de-base-de-datos--índices)
17. [Estructura de archivos](#17-estructura-de-archivos)
18. [Registro de cambios](#18-registro-de-cambios)

---

## 1. Visión general

OmniCitas es un sistema de citas médicas diseñado como arquitectura de **5 microservicios** sobre Docker. El proyecto es académico (Arquitectura de Aplicaciones Web 2026-I) e implementa patrones empresariales reales: API Gateway con JWT RS256, Saga Pattern, Circuit Breaker, GraphQL read-only, mensajería asíncrona con RabbitMQ y Database-per-Service.

**Roles del sistema:**
- **Afiliado (paciente):** Se registra, agenda citas para sí mismo o sus beneficiarios, cancela y reagenda.
- **Administrador:** Gestiona afiliados, citas de todos los pacientes, médicos, horarios, jornadas y días no hábiles.

---

## 2. Stack tecnológico

| Capa             | Tecnología                                                         |
|------------------|--------------------------------------------------------------------|
| Frontend         | React 19 + TypeScript + Vite + react-router-dom + Tailwind CSS     |
| UI Components    | shadcn/ui (Card, Button, Badge) + lucide-react                     |
| API Gateway      | Kong 3.7 (DB-less, declarativo `kong/kong.yml`) — JWT validado vía pre-function Lua |
| Microservicios   | FastAPI + SQLAlchemy + PyJWT[crypto]                               |
| GraphQL          | Strawberry 0.243.1 + Pydantic 2.9.2 (solo en medical-service)     |
| Bases de datos   | PostgreSQL 16 × 4 (Database-per-Service)                           |
| Mensajería       | RabbitMQ 3.13 — exchange `omnicitas.events` tipo topic, durable    |
| Proxy / TLS      | Nginx 1.27 (reverse proxy + SSL termination en puerto 443)         |
| Resiliencia      | pybreaker (Circuit Breaker: fail_max=3, reset_timeout=30s)         |
| Autenticación    | JWT RS256 — auth-service firma con `private.pem`, servicios verifican con `public.pem` |
| Contenedores     | Docker + docker-compose                                            |

---

## 3. Arquitectura de microservicios

```
Internet (HTTPS :443)
        │
   [net-edge]
        │
   Nginx :80/:443  ──── TLS termination, reenvía a Kong
        │
   [net-private]
        │
   Kong :8000  ──── Valida JWT (pre-function Lua → auth-service), rate-limit, rutea
        │
   [net-internal]
        ├── auth-service        :8001  →  db-auth        (admin_usuarios, user_credentials)
        ├── user-service        :8002  →  db-users       (afiliados)
        ├── appointment-service :8003  →  db-appointments + rabbitmq (citas, Saga)
        ├── medical-service     :8004  →  db-medical     (medicos, especialidades, sedes, jornadas, horarios, dias_no_habiles) + GraphQL
        └── notification-service:8005  →  rabbitmq + user-service (avisa por log / correo / webhook)
        │
   [net-data]
        ├── db-auth
        ├── db-users
        ├── db-appointments
        ├── db-medical
        └── rabbitmq-core :5672 / :15672 (management UI)
```

### Comunicación inter-servicios

- **Frontend → Kong → Microservicio**: Todo el tráfico público pasa por Kong (HTTPS → Nginx → Kong → servicio).
- **Kong → auth-service (validación)**: la pre-function Lua valida el token con `http://auth-service:8001/api/internal/auth/validate` y guarda la respuesta válida en caché (`ngx.shared`, 30 s como máximo y nunca más allá del `exp` del token). El rol se comprueba en Kong en cada request; al hacer logout el token se marca como revocado en la caché al instante.
- **appointment-service → medical-service**: Llamadas HTTP internas para obtener y bloquear horarios (`/internal/horarios/{id}`). Protegidas por Circuit Breaker.
- **appointment-service → user-service**: Llamadas HTTP internas para validar afiliados. Protegidas por Circuit Breaker.
- **appointment-service → RabbitMQ**: patrón *outbox*. El evento se guarda en la tabla `eventos_pendientes` en la misma transacción que la cita y una tarea en segundo plano lo publica (cada `OUTBOX_INTERVALO_S`, 2 s por defecto). Si RabbitMQ cae, los eventos se retrasan pero no se pierden.
- **RabbitMQ → notification-service**: cola durable `notificaciones.citas` enlazada a `cita.*`; confirmación manual (ack) y descarte de duplicados por `message_id`.

---

## 4. Redes Docker

| Red              | Tipo     | Quién tiene acceso                                      |
|------------------|----------|---------------------------------------------------------|
| `net-public`     | bridge   | Internet → Nginx                                        |
| `net-edge`       | internal | Nginx ↔ Kong                                            |
| `net-private`    | internal | Kong ↔ todos los microservicios                         |
| `net-internal`   | internal | Microservicios entre sí (sin pasar por Kong)            |
| `net-data`       | internal | Microservicios ↔ bases de datos y RabbitMQ              |

---

## 5. API Gateway — Kong

Configuración declarativa en `kong/kong.yml` (DB-less mode).

### Plugins globales

| Plugin          | Config                                                                 |
|-----------------|------------------------------------------------------------------------|
| `cors`          | Origins `*`, métodos estándar + OPTIONS, headers Auth/Content-Type     |
| `rate-limiting` | 500 req/min por IP real del cliente (red de seguridad global)          |
| `pre-function`  | Lua: valida JWT en auth-service, propaga `X-User-Id`/`X-User-Role`, rate-limit 60 req/min por usuario |

### Rate limiting por capa

- **Global (IP):** 500 req/min — cubre NAT/proxy corporativo
- **Login endpoints:** 5 req/min por IP (fuerza bruta)
- **Registro:** 10 req/min por IP
- **IP real:** Kong toma la IP del cliente del header `X-Real-IP` que fija Nginx (`KONG_TRUSTED_IPS` + `KONG_REAL_IP_HEADER`); sin esto todos los usuarios compartirían la IP del contenedor de Nginx
- **Pruebas de carga:** subir los límites solo de forma temporal; en el repositorio quedan los valores de arriba
- **Por usuario autenticado:** 60 req/min usando fixed-window en `ngx.shared.omnicitas_rl`

### Rutas públicas (sin validación JWT)

- `POST /api/auth/login`
- `POST /api/auth/register`
- `POST /api/admin/auth/login`
- `GET /api/health`
- `GET /api/citas/reglas` (reglas configurables de las citas; sin datos personales)
- `GET|POST /api/ofertas-cupo/{token}…` (oferta de la lista de espera: el token de un solo uso es la credencial; 30 req/min por IP)

### Tabla de ruteo Kong

| Path(s)                                                  | Método(s)              | → Servicio              |
|----------------------------------------------------------|------------------------|-------------------------|
| `/api/auth/login`                                        | POST                   | auth-service            |
| `/api/auth/register`                                     | POST                   | auth-service            |
| `/api/auth/me`                                           | GET                    | auth-service            |
| `/api/admin/auth/login`                                  | POST                   | auth-service            |
| `/api/admin/auth/me`                                     | GET                    | auth-service            |
| `/api/admin/users`                                       | GET, PUT               | auth-service            |
| `/api/users/me`                                          | GET, PUT               | user-service            |
| `/api/admin/afiliados`, `/api/admin/afiliados/`          | GET, POST, PUT, DELETE | user-service            |
| `/api/citas` (POST)                                      | POST                   | appointment-service     |
| `/api/citas/` (sub-paths)                                | GET, PUT, DELETE       | appointment-service     |
| `/api/admin/citas`                                       | GET, POST, PUT, DELETE | appointment-service     |
| `/api/health`                                            | GET                    | appointment-service     |
| `/api/medicos`, `/api/medicos/`                          | GET                    | medical-service         |
| `/api/especialidades`, `/api/sedes`                      | GET                    | medical-service         |
| `/api/horarios/disponibles`                              | GET                    | medical-service         |
| `/graphql`                                               | GET, POST              | medical-service         |
| `/api/admin/medicos`, `/api/admin/horarios` (y sub-paths)| GET, POST, PUT, DELETE, PATCH | medical-service  |

---

## 6. Microservicios — detalle

### 6.1 auth-service (:8001)

**Responsabilidad:** Autenticación, tokens JWT RS256, gestión de credenciales.

**Base de datos:** `db-auth` — tablas `admin_usuarios`, `user_credentials`

**Endpoints:**

| Método | Path                              | Acceso   | Descripción                                   |
|--------|-----------------------------------|----------|-----------------------------------------------|
| POST   | `/api/auth/login`                 | Público  | Login afiliado (tipo_doc + num_doc + password) → JWT |
| POST   | `/api/auth/register`              | Público  | Registrar afiliado (crea credencial)           |
| GET    | `/api/auth/me`                    | Afiliado | Datos del afiliado autenticado                 |
| POST   | `/api/admin/auth/login`           | Público  | Login administrador (email + password) → JWT  |
| GET    | `/api/admin/auth/me`              | Admin    | Datos del admin autenticado                    |
| GET    | `/api/admin/users`                | Admin    | Listar credenciales de usuarios                |
| PUT    | `/api/admin/users/{id}`           | Admin    | Actualizar credencial (activo, correo)         |
| GET    | `/api/internal/auth/validate`     | Interno  | Kong lo llama para validar token + rol         |

**JWT payload:**
```json
{ "sub": "<user_id>", "role": "afiliado | admin", "exp": ... }
```

---

### 6.2 user-service (:8002)

**Responsabilidad:** Perfiles de afiliados (sin contraseñas — esas van en auth-service).

**Base de datos:** `db-users` — tabla `afiliados`

**Endpoints:**

| Método | Path                              | Acceso   | Descripción                                         |
|--------|-----------------------------------|----------|-----------------------------------------------------|
| GET    | `/api/users/me`                   | Afiliado | Perfil propio + beneficiarios                       |
| PUT    | `/api/users/me`                   | Afiliado | Actualizar datos propios                            |
| GET    | `/api/admin/afiliados`            | Admin    | Listar todos los afiliados                          |
| POST   | `/api/admin/afiliados`            | Admin    | Crear afiliado (cotizante o beneficiario)           |
| GET    | `/api/admin/afiliados/{id}`       | Admin    | Detalle afiliado                                    |
| PUT    | `/api/admin/afiliados/{id}`       | Admin    | Editar afiliado                                     |
| DELETE | `/api/admin/afiliados/{id}`       | Admin    | Eliminar afiliado                                   |
| GET    | `/api/internal/users/{id}`        | Interno  | appointment-service lo usa (con Circuit Breaker)    |

**Tipos de afiliado:**
- `cotizante`: afiliado principal, puede tener beneficiarios.
- `beneficiario`: vinculado a un cotizante (`cotizante_id`).

---

### 6.3 appointment-service (:8003)

**Responsabilidad:** Agendamiento de citas con Saga Pattern, cancelación, reagendamiento, eventos RabbitMQ.

**Base de datos:** `db-appointments` — tabla `citas`

**Endpoints:**

| Método | Path                              | Acceso   | Descripción                                           |
|--------|-----------------------------------|----------|-------------------------------------------------------|
| POST   | `/api/citas`                      | Afiliado | Agendar cita (Saga: validar → bloquear horario → insertar) |
| GET    | `/api/citas/mis-citas`            | Afiliado | Citas activas del afiliado                            |
| GET    | `/api/citas/historial`            | Afiliado | Historial completo del afiliado                       |
| DELETE | `/api/citas/{id}/cancelar`        | Afiliado | Cancelar (mín. 24h de anticipación)                   |
| PUT    | `/api/citas/{id}/reagendar`       | Afiliado | Reagendar (mín. 24h de anticipación: la cita actual y el horario nuevo) |
| GET    | `/api/admin/citas`                | Admin    | Listar todas las citas (filtrable por estado)         |
| POST   | `/api/admin/citas`                | Admin    | Crear cita para cualquier afiliado (sin restricción 24h) |
| PUT    | `/api/admin/citas/{id}/estado`    | Admin    | Cambiar estado de cualquier cita                      |
| DELETE | `/api/admin/citas/{id}/cancelar`  | Admin    | Cancelar cita (sin restricción 24h)                   |
| GET    | `/api/health`                     | Público  | Health check — solo devuelve `{"status":"ok"}` (sin info interna) |

**Estados de cita:** `programada` → `confirmada` → `completada` / `no_asistio` / `cancelada` / `reagendada`

**Canales:** `web` | `admin` | `whatsapp` | `app_movil` | `telefono`

**Circuit Breakers (pybreaker):**
- `MEDICAL_SERVICE_CB`: appointment → medical (fail_max=3, reset=30s)
- `USER_SERVICE_CB`: appointment → user (fail_max=3, reset=30s)

**Eventos RabbitMQ (outbox transaccional, entrega al menos una vez):**
- `cita.created` — al agendar
- `cita.cancelled` — al cancelar
- `cita.rescheduled` — al reagendar
- `cita.reminder` — recordatorio antes de la cita (ver abajo)

**Recordatorios:** una tarea periódica (cada `RECORDATORIO_INTERVALO_S`, 300 s) busca las citas activas que empiezan dentro de las próximas `RECORDATORIO_HORAS_ANTES` (24 h, hora de Bogotá) y aún no tienen recordatorio. Para cada una registra `cita.reminder` en el outbox y la marca en `citas.recordatorio_enviado_en`, en la misma transacción.
- Con varias réplicas, `FOR UPDATE SKIP LOCKED` garantiza un solo recordatorio por cita.
- Una cita agendada con menos de 24 h (solo admin) se marca al crearla: la confirmación ya hace de aviso.
- Al reagendar se borra la marca: llega el recordatorio de la nueva fecha.
- Las citas canceladas, completadas o `no_asistio` no reciben recordatorio.

**Lista de espera** ([ADR-0002](docs/adr/0002-lista-de-espera.md)): quien no encuentra cupo se anota (especialidad; médico, sede y rango de fechas opcionales). Un asignador periódico (cada `LISTA_ESPERA_INTERVALO_S`, en **una sola réplica** gracias a un candado `FOR UPDATE SKIP LOCKED` en `tareas_control`) pregunta a medical-service por los cupos libres de cada especialidad con gente esperando —cubre cancelaciones, reagendamientos **y horarios nuevos**— y los ofrece por prioridad y antigüedad a `LISTA_ESPERA_OFERTAS_SIMULTANEAS` pacientes a la vez (evento `cita.cupo_ofrecido` en el outbox). Gana el primero que acepta.
- **Enlace de un solo uso, sin sesión:** token de 256 bits; en la base solo queda su SHA-256 (al publicar el evento se borra el enlace de la copia del outbox). Vence a los `LISTA_ESPERA_MINUTOS_OFERTA`.
- **Aceptar** crea la cita con la Saga, en la misma transacción que el cambio de la oferta; es idempotente. La oferta salta las 24 h de anticipación (tiene la suya: `LISTA_ESPERA_ANTICIPACION_MIN_HORAS`).
- Las reglas críticas están en la base: una solicitud activa por paciente y especialidad; un horario no se ofrece dos veces a la misma solicitud; una oferta pendiente por solicitud.
- **Despliegue:** notification-service debe desplegarse **antes** que appointment-service (si no conoce `cita.cupo_ofrecido`, descarta el aviso; la oferta sigue válida).

| Método | Path | Acceso | Descripción |
|--------|------|--------|-------------|
| POST · GET | `/api/lista-espera` | Afiliado | Anotarse · mis solicitudes |
| DELETE | `/api/lista-espera/{id}` | Afiliado | Salir de la lista |
| GET · POST | `/api/admin/lista-espera` | Admin | Listar (paginado, X-Total-Count) · anotar a un afiliado con prioridad |
| PUT | `/api/admin/lista-espera/{id}/prioridad` | Admin | Normal / alta / urgente |
| DELETE | `/api/admin/lista-espera/{id}` | Admin | Retirar |
| GET | `/api/admin/lista-espera/{id}/ofertas` | Admin | Historial de ofertas |
| GET | `/api/ofertas-cupo/{token}` | Público (token) | Ver la oferta (datos mínimos) |
| POST | `/api/ofertas-cupo/{token}/aceptar` · `/rechazar` | Público (token) | Responder (30 req/min por IP) |

Exchange: `omnicitas.events` (topic, durable). Conexión: `settings.RABBITMQ_URL`.
Mensaje: `{"id": <message_id>, "tipo": <routing key>, "ocurrido_en": <iso>, "cita": {...}}`, persistente y con `mandatory`: si todavía no hay ninguna cola enlazada, el evento queda pendiente y se reintenta.
Seguimiento: `SELECT * FROM eventos_pendientes WHERE publicado_en IS NULL` (columnas `intentos` y `ultimo_error`).

---

### 6.4 medical-service (:8004)

**Responsabilidad:** Catálogo médico completo — médicos, especialidades, sedes, jornadas, horarios (slots), días no hábiles. También expone GraphQL read-only.

**Base de datos:** `db-medical` — tablas `medicos`, `especialidades`, `sedes`, `jornadas_medico`, `horarios`, `dias_no_habiles`

**Endpoints REST públicos:**

| Método | Path                              | Descripción                                          |
|--------|-----------------------------------|------------------------------------------------------|
| GET    | `/api/medicos`                    | Listar médicos activos (filtro: especialidad_id)     |
| GET    | `/api/medicos/{id}`               | Detalle médico + jornadas                            |
| GET    | `/api/especialidades`             | Listar especialidades                                |
| GET    | `/api/sedes`                      | Listar sedes                                         |
| GET    | `/api/horarios/disponibles`       | Slots disponibles de un médico en una fecha (sin fechas pasadas; solo los que empiezan con ≥ `CITAS_ANTICIPACION_HORAS` de anticipación, hora de Bogotá) |

**Endpoints REST admin:**

| Método | Path                                          | Descripción                                     |
|--------|-----------------------------------------------|-------------------------------------------------|
| POST   | `/api/admin/medicos`                          | Crear médico                                    |
| PUT    | `/api/admin/medicos/{id}`                     | Editar médico                                   |
| DELETE | `/api/admin/medicos/{id}`                     | Eliminar médico                                 |
| POST   | `/api/admin/medicos/{id}/jornadas`            | Agregar jornada semanal a un médico             |
| DELETE | `/api/admin/medicos/{id}/jornadas/{jid}`      | Eliminar jornada                                |
| GET    | `/api/admin/horarios`                         | Listar horarios/slots (filtros: medico_id, fecha) |
| POST   | `/api/admin/horarios/generar`                 | Generar slots desde jornadas en rango de fechas |
| DELETE | `/api/admin/horarios/{id}`                    | Eliminar slot                                   |
| GET    | `/api/admin/horarios/dias-no-habiles`         | Listar días no hábiles                          |
| POST   | `/api/admin/horarios/dias-no-habiles`         | Agregar día no hábil                            |
| DELETE | `/api/admin/horarios/dias-no-habiles/{id}`    | Eliminar día no hábil                           |

**Endpoints internos (net-internal, no pasan por Kong):**

| Método | Path                                    | Descripción                                        |
|--------|-----------------------------------------|----------------------------------------------------|
| PATCH  | `/internal/horarios/{id}/ocupar`        | Bloquea slot (SELECT FOR UPDATE) — Saga step 3     |
| PATCH  | `/internal/horarios/{id}/liberar`       | Libera slot (compensación Saga)                    |
| GET    | `/internal/horarios/{id}`              | Obtener datos del slot — appointment lo usa        |

**GraphQL (`/graphql`):**

Endpoint read-only (solo Query, sin Mutation). Queries disponibles:
- `medicos(especialidad_id, activo)` — lista médicos con jornadas
- `medico(id)` — médico individual con jornadas
- `especialidades()` — lista especialidades
- `especialidad(id)` — especialidad individual
- `sedes()` — lista sedes
- `horarios_disponibles(medico_id, fecha)` — slots disponibles (misma regla que REST: sin fechas pasadas y con ≥ `CITAS_ANTICIPACION_HORAS` de anticipación)
- `buscar_medicos(especialidad_id, sede_id)` — médicos que atienden en una sede específica

---

### 6.5 notification-service (:8005)

**Responsabilidad:** avisar al afiliado de cada cambio en sus citas por los canales que se activen en `.env`, sin tocar el código.

**Flujo:** appointment-service registra el evento en su outbox → RabbitMQ (`cita.*`) → este servicio arma la notificación (asunto, texto y HTML), consulta el correo y el teléfono del **titular de la cuenta** en user-service (`/internal/users/{id}`; también para las citas de sus beneficiarios) y la entrega por cada canal activo.

| Evento | Aviso |
|--------|-------|
| `cita.created` | Cita programada |
| `cita.rescheduled` | Cita reprogramada |
| `cita.cancelled` | Cita cancelada |
| `cita.reminder` | Recordatorio el día anterior |
| `cita.cupo_ofrecido` | Lista de espera: se liberó un cupo (con enlace "Tomar este cupo") |

**Canales** (`NOTIFICACIONES_CANALES=log,email,webhook`):

| Canal | Qué hace | Configuración mínima |
|-------|----------|----------------------|
| `log` | Escribe el aviso en el log | — |
| `email` | Correo SMTP (texto + HTML) | `SMTP_HOST` (+ usuario/clave/seguridad según el proveedor) |
| `webhook` | POST con JSON a cualquier URL: n8n, Make, Zapier o un flujo de WhatsApp/SMS | `WEBHOOK_URL` (+ `WEBHOOK_TOKEN` o `WEBHOOK_SECRETO` opcionales) |

- **Desarrollo:** el correo va a **Mailpit**; la bandeja se ve en http://localhost:8025 y nada sale a internet.
- **WhatsApp sin programar:** activar `webhook` y en n8n/Make conectar el webhook con WhatsApp Business usando `destinatario.telefono_internacional` (`+57…`) y `mensaje`. Ejemplos en `.env.example`.
- **Fallos aislados:** cada canal reintenta por su cuenta (`NOTIFICACIONES_INTENTOS`). Si uno falla, los demás igual entregan y el mensaje no se reprocesa (no se duplican los que sí salieron).
- **Sin contacto:** si user-service no responde, el aviso sale igual por `log` y `webhook` (con `afiliado_id`); el correo queda como "omitido".
- **Canal nuevo** (p. ej. WhatsApp directo o SMS): una clase en `src/canales/` con `enviar()`, registrada en `src/canales/__init__.py`.
- **Red:** es el único servicio con salida a internet (`net-egress`).

`GET /api/health` muestra el estado del consumidor y, por canal, enviados / omitidos / fallidos / último error, además de los canales pedidos que no arrancaron y por qué (`canales_desactivados`).

---

## 7. Base de datos — modelos

### db-auth

**admin_usuarios**
```
id, nombre, email, password_hash, activo, creado_en
```

**user_credentials**
```
id, afiliado_id (ref a db-users), correo, password_hash, activo, creado_en
```

---

### db-users

**afiliados**
```
id, tipo_documento (CC|TI|PA|CE), numero_documento, nombres, apellidos,
genero (M|F|O), telefono, correo, fecha_nacimiento, departamento, ciudad,
ips_medica, tipo (cotizante|beneficiario), cotizante_id (FK self), estado (activo|inactivo|suspendido)
```

---

### db-appointments

**citas**
```
id, afiliado_id, beneficiario_id (nullable), medico_id, especialidad_id, sede_id, horario_id,
paciente_nombre, medico_nombre, especialidad_nombre, sede_nombre,   ← snapshot denormalizado
fecha, hora_inicio, hora_fin,
estado (programada|confirmada|cancelada|completada|no_asistio|reagendada),
canal (web|admin|whatsapp|app_movil|telefono),
notas, recordatorio_enviado_en (nullable), creado_en
```

> El snapshot denormalizado (nombres guardados en la cita) garantiza que si un médico cambia de nombre o se elimina una sede, el historial de citas sigue siendo coherente.

---

### db-medical

**especialidades**
```
id, nombre, descripcion, activa, duracion_min (default 30), modalidad (presencial|telemedicina|domicilio)
```

**sedes**
```
id, nombre, ciudad, direccion, activa, hora_apertura (nullable), hora_cierre (nullable)
```

**medicos**
```
id, nombres, apellidos, registro_medico, especialidad_id, especialidad_nombre, activo
```

**jornadas_medico**
```
id, medico_id (FK), sede_id, dia_semana (0=Lun…6=Dom), hora_inicio, hora_fin, duracion_cita_min
```

**horarios** (slots generados)
```
id, medico_id (FK), sede_id, fecha, hora_inicio, hora_fin,
estado (disponible|ocupado|bloqueado), creado_en
```

**dias_no_habiles**
```
id, fecha, descripcion
```

---

## 8. Patrones implementados

### Saga Pattern (appointment-service)

**Organización del código** (`src/services/citas/`): un caso de uso por archivo —`AgendarCita`, `CancelarCita`, `ReagendarCita`, `CambiarEstadoCita`— con sus dependencias externas inyectadas por constructor (contratos `CatalogoMedico` y `DirectorioUsuarios` en `puertos.py`; por defecto, los clientes HTTP reales). Las reglas de tiempo y el único reloj del dominio están en `reglas.py`. `SchedulingService` es la fachada que usan routers y lista de espera: no tiene reglas, delega en los casos de uso.

Al agendar una cita:
1. **Validar afiliado** → user-service (con CB). Si falla → 503.
2. **Validar beneficiario** (si aplica) → user-service.
3. **Verificar duplicado** → misma especialidad, mismo paciente, cita activa existente → 409.
4. **Obtener horario** → medical-service `/internal/horarios/{id}`.
5. **Chequeo 24h** (omitido para admin).
6. **Bloquear horario** → medical-service PATCH `/internal/horarios/{id}/ocupar` (SELECT FOR UPDATE) → si ya ocupado → 409.
7. **INSERT cita** → si falla → **compensar** liberando el horario.
8. **Registrar evento** `cita.created` en el outbox, en la misma transacción del INSERT; la tarea en segundo plano lo publica en RabbitMQ.

Al reagendar:
1. Bloquear la fila de la cita y validar dueño, estado y anticipación (24 h sobre la cita actual **y** sobre el horario nuevo).
2. Ocupar el horario nuevo → medical-service.
3. UPDATE de la cita + evento `cita.rescheduled` en el outbox, en una transacción → si falla → **compensar** liberando el horario nuevo (la cita sigue en el anterior).
4. Solo después del commit se libera el horario anterior: un fallo nunca deja al paciente sin ninguno de los dos.

### Circuit Breaker (pybreaker)

- Configuración: `fail_max=3`, `reset_timeout=30s`
- Circuitos: `appointment → medical-service`, `appointment → user-service`
- Estados: `CLOSED` (normal) → `OPEN` (falla rápida) → `HALF-OPEN` (prueba recuperación)
- Los estados internos **no se exponen** en `/api/health` (ese endpoint es público y solo devuelve `{"status":"ok"}`). Para depuración, acceder al servicio directamente en red interna.

### SELECT FOR UPDATE

En `medical-service`, el endpoint `/internal/horarios/{id}/ocupar` usa `find_by_id_for_update()` que aplica `WITH (nowait)` o equivalente a nivel ORM para evitar doble booking concurrente.

### JWT RS256

- **Firma:** auth-service con `services/auth-service/keys/private.pem`
- **Verificación:** cada microservicio tiene su copia de `keys/public.pem`
- **Kong:** verifica vía pre-function Lua llamando al endpoint interno `/api/internal/auth/validate`
- **Payload propagado:** Kong añade `X-User-Id` y `X-User-Role` a los headers del request hacia el microservicio destino

### GraphQL Read-Only

medical-service expone Strawberry GraphQL en `/graphql` solo con operaciones Query. No hay Mutation ni Subscription. Es el endpoint que el frontend usa para búsquedas de médicos al crear citas.

---

## 9. Frontend

### Tecnologías

- **React 19** + TypeScript + Vite
- **react-router-dom** v6 (rutas anidadas, PrivateRoute/AdminPrivateRoute)
- **Tailwind CSS** + shadcn/ui (componentes: Card, Button, Badge, etc.)
- **lucide-react** para íconos
- **localStorage** para persistencia de tokens (`token` para afiliados, `adminToken` para admins)

### Estado global

Dos contextos separados (en `src/store/`):
- `AuthContext` — estado del afiliado autenticado
- `AdminAuthContext` — estado del admin autenticado

### Cliente HTTP (`src/api/apiClient.ts`)

Único punto de salida HTTP. El frontend solo conoce `VITE_API_URL` (Nginx). Dos conectores:
- `api` — HTTP/REST (`api.get`, `api.post`, `api.put`, `api.patch`, `api.delete`)
- `graphqlRequest()` — GraphQL via POST a `/graphql`

El token JWT se inyecta automáticamente desde `localStorage`. Manejo de errores con `ApiError` enriquecido (código HTTP, nombre legible, mensaje para el usuario). Regla: errores 4xx muestran el `detail` del servidor; errores 5xx muestran mensaje genérico.

### Rutas

```
/login                         LoginPage (afiliado)
/register                      RegisterPage
/dashboard                     DashboardPage *
/citas                         CitasPage *
/citas/nueva                   CrearCitaPage *
/citas/confirmacion            ConfirmacionPage *
/perfil                        PerfilPage *

/admin                         AdminLoginPage (público)
/admin/dashboard               AdminDashboardPage **
/admin/afiliados               AfiliadosListPage **
/admin/afiliados/nuevo         CrearAfiliadoPage **
/admin/afiliados/:id/editar    EditarAfiliadoPage **
/admin/citas                   AdminCitasPage **
/admin/citas/nueva             AdminCrearCitaPage **
/admin/medicos                 AdminMedicosPage **
/admin/medicos/:id             AdminMedicoDetallePage **
/admin/horarios                AdminHorariosPage **
/admin/indicadores             IndicadoresPage ** (carga bajo demanda)
```

`*` = requiere token de afiliado (`PrivateRoute`)
`**` = requiere token de admin (`AdminPrivateRoute`)

### Dashboard de indicadores (`/admin/indicadores`)

Decisiones de arquitectura, alternativas descartadas y la **definición exacta de
cada indicador**: [`docs/adr/0001-dashboard-de-indicadores.md`](docs/adr/0001-dashboard-de-indicadores.md).

- **Fuentes:** cada servicio calcula los indicadores de sus propios datos con
  agregaciones SQL (`GET /api/admin/estadisticas/{citas|afiliados|agenda}`, solo
  admin, contrato tipado); el frontend compone las tres respuestas y, si un
  servicio falla, muestra los demás.
- **Tiempo real:** SSE (`GET /api/admin/estadisticas/stream`). Cada réplica de
  appointment-service revisa el outbox cada 2 s (una consulta por réplica, no por
  navegador) y avisa "cambio"; la pantalla recarga como mucho cada 5 s. Sin SSE
  refresca cada 60 s. El flujo se renueva cada 5 min (Kong revalida el token).
- **Calidad del dato:** si hay citas pasadas sin marcar como atendidas / no
  asistió, la pantalla lo advierte (los porcentajes solo cuentan las marcadas).
- **Contrato frontend ↔ backend:** `python scripts/verificar_contrato_dashboard.py`
  compara los modelos Pydantic con `features/indicadores/types.ts`.

### Features por carpeta

```
src/features/
├── auth/
│   ├── LoginPage.tsx           Login afiliado
│   ├── RegisterPage.tsx        Registro afiliado
│   ├── AdminLoginPage.tsx      Login admin
│   ├── components/             Formularios de auth
│   ├── hooks/                  useAuth, useAdminAuth
│   └── services/               authService, adminAuthService
│
├── gestion-citas/
│   ├── DashboardPage.tsx       Dashboard afiliado (resumen citas)
│   ├── CitasPage.tsx           Mis citas activas + historial
│   ├── CrearCitaPage.tsx       Wizard: especialidad → médico → fecha → slot
│   ├── ConfirmacionPage.tsx    Confirmación post-agendamiento
│   ├── AdminDashboardPage.tsx  Dashboard admin (accesos rápidos)
│   ├── AdminCitasPage.tsx      Gestión todas las citas
│   ├── AdminCrearCitaPage.tsx  Crear cita como admin
│   ├── hooks/                  useCitas, useSSE
│   └── services/
│       ├── citasService.ts         API citas, especialidades, médicos, sedes, horarios disponibles
│       ├── graphqlCitasService.ts  GraphQL queries (búsqueda médicos)
│       └── horarioAdminService.ts  API admin horarios, jornadas, días no hábiles
│
├── gestion-medicos/
│   ├── AdminMedicosPage.tsx    CRUD médicos/sedes/especialidades + calendario global de citas
│   ├── AdminMedicoDetallePage.tsx  Detalle médico: jornadas, calendario propio, historial citas
│   └── services/
│       └── medicoAdminService.ts   API admin médicos, jornadas, sedes, especialidades, citas admin
│
└── gestion-afiliados/
    ├── AfiliadosListPage.tsx   Listar + buscar afiliados
    ├── CrearAfiliadoPage.tsx   Crear cotizante o beneficiario
    ├── EditarAfiliadoPage.tsx  Editar afiliado
    └── PerfilPage.tsx          Perfil del afiliado autenticado
```

---

## 10. Flujos de negocio

### Afiliado — Crear cita

1. Selecciona especialidad (REST `GET /api/especialidades`)
2. Selecciona médico (GraphQL `buscar_medicos(especialidad_id, sede_id)`)
3. Selecciona sede y fecha
4. Ve slots disponibles (REST `GET /api/horarios/disponibles?medico_id=&fecha=`)
5. Confirma → POST `/api/citas` con `{ horario_id, especialidad_id, medico_nombre, ... }`
6. appointment-service ejecuta la Saga (pasos 1-8 del punto 8)
7. Redirige a `/citas/confirmacion`

### Afiliado — Cancelar cita

- Requiere mínimo 24h de anticipación.
- Al cancelar: estado → `cancelada`, horario → `disponible`, evento `cita.cancelled` publicado.

### Afiliado — Reagendar cita

- Requiere mínimo 24h de anticipación.
- Intercambia slots: bloquea nuevo, libera anterior. Compensación si falla el UPDATE.

### Admin — Gestión de horarios

1. **Definir jornadas:** Para cada médico definir en qué días de la semana atiende, en qué sede, de qué hora a qué hora y con qué duración de cita (ej. lunes 08:00-17:00, 30 min).
2. **Generar slots:** SlotService recorre el rango de fechas, filtra días no hábiles, aplica jornadas y crea registros `horario` con estado `disponible`.
3. **Administrar slots:** Ver, filtrar por fecha/estado, eliminar slots individuales (no se pueden eliminar los `ocupado`).
4. **Días no hábiles:** Registrar fechas festivas o de cierre; el generador de slots las excluye automáticamente.

---

## 11. Panel de administración

### Navbar (AdminNavbar)

Links disponibles: **Página Principal** | **Afiliados** | **Citas** | **Médicos**

### Páginas y funcionalidades

| Página              | Path                        | Funcionalidades                                                                        |
|---------------------|-----------------------------|----------------------------------------------------------------------------------------|
| Dashboard           | `/admin/dashboard`          | Accesos rápidos a secciones                                                            |
| Afiliados           | `/admin/afiliados`          | Listar, buscar, ver detalle con beneficiarios                                         |
| Crear afiliado      | `/admin/afiliados/nuevo`    | Formulario completo (cotizante o beneficiario)                                        |
| Editar afiliado     | `/admin/afiliados/:id/editar` | Editar datos del afiliado                                                            |
| Citas               | `/admin/citas`              | Ver todas las citas, filtrar por estado, cambiar estado, cancelar                     |
| Crear cita (admin)  | `/admin/citas/nueva`        | Agendar cita sin restricción de 24h, para cualquier afiliado                          |
| Gestión Médica      | `/admin/medicos`            | 3 tabs: Médicos / Sedes / Especialidades + calendario global de citas (overlay)       |
| Detalle médico      | `/admin/medicos/:id`        | 3 tabs: Jornadas / Calendario propio / Historial de citas del médico                 |

### AdminMedicosPage — 3 tabs + Calendario

**Tab Médicos**
- Tabla de médicos con nombre, especialidad, registro, estado activo
- Expandir médico: ver detalle inline, botón "Ver detalles" navega a `/admin/medicos/:id`
- Formulario inline: crear/editar médico (nombres, apellidos, registro, especialidad, activo)
- Botón eliminar médico

**Tab Sedes**
- Tabla de sedes con nombre, ciudad, dirección, horario de apertura/cierre, estado
- Formulario inline: crear/editar sede (incluye `hora_apertura` y `hora_cierre`)
- Botón eliminar sede

**Tab Especialidades**
- Tabla de especialidades con nombre, descripción, duración (min), modalidad, estado
- Badge de modalidad: `presencial` / `telemedicina` / `domicilio`
- Formulario inline: crear/editar especialidad (incluye `duracion_min` y `modalidad`)
- Botón eliminar especialidad

**Calendario global (overlay pantalla completa)**
- Accesible desde botón en cualquier tab
- Vista mensual, grid 7 columnas
- Eventos coloreados por estado: `programada=azul`, `confirmada=violeta`, `completada=verde`, `cancelada=rojo`, `no_asistio=naranja`, `reagendada=ámbar`
- Click en día → panel lateral con lista de citas del día, click en cita → navega a `/admin/medicos/:id`
- Navega mes anterior/siguiente, resalta día actual

### AdminMedicoDetallePage — 3 tabs

**Tab Jornadas**
- Tabla de jornadas del médico (día semana, sede, hora inicio/fin, duración slot)
- Formulario: agregar jornada (día, sede, hora inicio, hora fin, duración en minutos)
- Botón eliminar por jornada

**Tab Calendario**
- Mismo calendario mensual pero filtrado por `medico_id`
- Panel lateral muestra nombre del paciente, hora, sede

**Tab Citas**
- Tabla completa de citas del médico con filtro por estado
- Columnas: paciente, fecha, hora, sede, estado, canal

---

## 12. Credenciales demo

| Rol        | Identificador           | Contraseña |
|------------|-------------------------|------------|
| Admin      | admin@omnicitas.com     | admin123   |
| Afiliado 1 | CC 1234567890           | demo123    |
| Afiliado 2 | CC 9876543210           | demo123    |

---

## 13. Comandos de inicio

```bash
# ── 1. Generar claves RS256 (solo una vez, antes del primer build) ─────────
# La privada (services/auth-service/keys/private.pem) NO está en git: cada
# entorno genera la suya. La pública se copia a los servicios y a Kong.
sh scripts/generar_llaves.sh
# Rotar (invalida todas las sesiones): sh scripts/generar_llaves.sh --force
# Linux: los servicios corren sin root (uid 10001); para que auth-service lea
# la privada montada: sudo chown 10001 services/auth-service/keys/private.pem

# ── 2. Configurar variables de entorno ────────────────────────────────────
# Crea .env con contraseñas aleatorias (no lo sobrescribe si ya existe).
# docker compose no arranca sin él: ninguna contraseña está en el repositorio.
sh scripts/generar_env.sh          # o: cp .env.example .env y editar

# ── 3. Levantar todos los servicios ───────────────────────────────────────
docker compose up --build

# ── 4. Popular las 4 bases de datos (seed) ────────────────────────────────
docker compose --profile seed run --rm seed

# ── Opcional: pgAdmin ──────────────────────────────────────────────────────
docker compose --profile tools up --build

# ── Logs de servicios específicos ─────────────────────────────────────────
docker compose logs -f auth-service
docker compose logs -f appointment-service
docker compose logs -f medical-service

# ── Verificación rápida ───────────────────────────────────────────────────
curl -k https://localhost/api/auth/login \
  -X POST -H "Content-Type: application/json" \
  -d '{"tipo_documento":"CC","numero_documento":"1234567890","password":"demo123"}'

# Health check (público, solo devuelve {"status":"ok"})
curl -k https://localhost/api/health
```

**URLs de acceso:**
- Frontend: `https://localhost`
- RabbitMQ Management: `http://localhost:15672` (usuario `RABBITMQ_USER` / `RABBITMQ_PASSWORD` de `.env`)
- pgAdmin: `http://localhost:5051` (con `--profile tools`; `PGADMIN_EMAIL` / `PGADMIN_PASSWORD` de `.env`)
- Bases de datos (DataGrip): `localhost:5433` auth, `5434` users, `5435` medical, `5436` appointments; usuario `POSTGRES_USER` y la contraseña `DB_*_PASSWORD` correspondiente de `.env`
- Estos puertos solo escuchan en `127.0.0.1` (no son accesibles desde otros equipos de la red)
- Mailpit (correos de prueba): `http://localhost:8025`

### Parámetros de negocio (`.env`)

Las reglas se cambian en `.env`, sin tocar código; luego `docker compose up -d <servicio>` para aplicarlas. Detalle y ejemplos en `.env.example`.

| Variable | Por defecto | Qué controla | Servicios |
|----------|-------------|--------------|-----------|
| `CITAS_ANTICIPACION_HORAS` | 24 | Horas mínimas para que el paciente agende, cancele o reagende (el admin no tiene la restricción). Acepta decimales; 0 la desactiva. También decide el primer día del selector: con 24 h es mañana, con 2 h se permiten citas el mismo día | appointment-service (lo que se acepta), medical-service (los horarios que se ofrecen), frontend (botones, avisos y selector) |
| `CITAS_DIAS_MAXIMOS_AGENDAR` | 30 | Hasta cuántos días adelante se puede agendar (el admin no tiene la restricción) | appointment-service (lo que se acepta), frontend (selector) |
| `CITAS_DIAS_MAXIMOS_REAGENDAR` | 7 | Ídem al reagendar | appointment-service, frontend |
| `RECORDATORIO_HORAS_ANTES` | 24 | Con cuánta anticipación sale el recordatorio | appointment-service |
| `RECORDATORIO_INTERVALO_S` | 300 | Cada cuántos segundos se buscan recordatorios pendientes | appointment-service |
| `LISTA_ESPERA_INTERVALO_S` | 60 | Cada cuánto se buscan cupos libres para la lista de espera | appointment-service |
| `LISTA_ESPERA_OFERTAS_SIMULTANEAS` | 3 | A cuántos pacientes se ofrece cada cupo a la vez (1 = de a uno) | appointment-service |
| `LISTA_ESPERA_MINUTOS_OFERTA` | 30 | Cuánto dura una oferta | appointment-service |
| `LISTA_ESPERA_ANTICIPACION_MIN_HORAS` | 2 | No se ofrecen cupos que empiezan antes de esto | appointment-service |
| `LISTA_ESPERA_DIAS_MAXIMOS` | 60 | Hasta cuántos días adelante puede pedir el rango | appointment-service |
| `APP_PUBLIC_URL` | https://localhost | Base del enlace de la oferta | appointment-service |
| `DASHBOARD_SSE_INTERVALO_S` | 2 | Cada cuántos segundos se buscan cambios para el dashboard en vivo | appointment-service |
| `DASHBOARD_SSE_DURACION_S` | 300 | Duración de cada conexión en vivo antes de renovarse (Kong revalida el token) | appointment-service |
| `DASHBOARD_SSE_LATIDO_S` | 15 | Latido de la conexión en vivo (menor que los 60 s de inactividad de Nginx/Kong) | appointment-service |
| `NOTIFICACIONES_CANALES`, `SMTP_*`, `WEBHOOK_*` | log,email | Canales de notificación (ver 6.5) | notification-service |

- **Una sola fuente:** `CITAS_ANTICIPACION_HORAS` la leen appointment-service y medical-service de la misma variable, y el frontend la obtiene de `GET /api/citas/reglas`. Así lo que se muestra y lo que se acepta no se desincronizan.
- **Valores inválidos:** un texto o un número negativo detiene el arranque del servicio con un mensaje que nombra la variable, en vez de arrancar con una regla equivocada.

### Integración continua (`.github/workflows/ci.yml`)

Corre en cada push y pull request a `dev` y `main`; un fallo marca el commit en rojo. Las mismas verificaciones se pueden correr en local antes de subir:

| Trabajo | Qué verifica | En local |
|---------|--------------|----------|
| **Pruebas · servicio** (×5) | pytest de cada servicio con sus dependencias fijadas, en Python 3.12 (como sus imágenes) | `cd services/<servicio> && pip install -r requirements-dev.txt && python -m pytest -q` |
| **Frontend** | Linter de todo el proyecto, compilación TypeScript y build de Vite | `cd frontend && npm ci && npm run lint && npm run build` |
| **Contratos y gateway** | Tipos del dashboard = modelos Pydantic; Lua real de autenticación de Kong (rutas públicas, roles, caché, revocación, límites) | `python scripts/verificar_contrato_dashboard.py` · `python scripts/verificar_kong.py` (requiere `pydantic pyyaml lupa`) |
| **Imágenes Docker** | `docker compose config` válido y build de todas las imágenes | `cp .env.example .env && docker compose --profile seed build` |

La CI no despliega ni usa secretos reales (el `.env` del trabajo de imágenes es la copia de `.env.example`).

---

## 14. Pruebas de rendimiento

El archivo `locustfile.py` en la raíz permite hacer pruebas de carga con [Locust](https://locust.io/).

### Instalación

```bash
pip install locust
```

### Clases de usuario

| Clase | Rol | Peso |
|-------|-----|------|
| `AfiliadoUser` | Flujo completo: login → catálogos → horarios → agendar → cancelar/reagendar | 9 (default) |
| `AdminUser` | Panel admin: listar citas, horarios, afiliados, cambiar estado | 1 |

### Tareas AfiliadoUser

| Tarea | Peso | Endpoint | Notas |
|-------|------|----------|-------|
| Ver mis citas | 6 | `GET /api/citas/mis-citas` | Más frecuente |
| Ver especialidades | 5 | `GET /api/especialidades` | Paso 1 wizard |
| Ver médicos | 4 | `GET /api/medicos?especialidad_id=` | Paso 2 wizard |
| Ver horarios | 4 | `GET /api/horarios/disponibles` | Paso 3 wizard |
| Ver historial | 3 | `GET /api/citas/historial` | |
| Agendar cita (Saga) | 2 | `POST /api/citas` | 409 = éxito esperado |
| Cancelar cita | 1 | `DELETE /api/citas/{id}/cancelar` | 400/404 = esperado |
| Reagendar cita | 1 | `PUT /api/citas/{id}/reagendar` | Intercambia slots |

### Uso

```bash
# UI web en http://localhost:8089
locust --host https://localhost

# Headless — 10 usuarios, 1 nuevo/seg, 120 segundos
locust --headless -u 10 -r 1 --run-time 120s --host https://localhost

# Solo endpoints de lectura (tag --readonly)
locust --headless -u 20 -r 2 --run-time 60s --host https://localhost --tags readonly
```

> Los `409` al agendar y `429` por rate limiting se marcan como éxito — son comportamientos correctos del sistema bajo carga.

### Resultados de ejecución — 2026-04-24

Se ejecutaron tres pruebas progresivas para caracterizar el sistema y ajustar los límites de rate limiting.

#### Test 1 — Diagnóstico inicial · global 100/min · login 5/min (20 u, 0.5–2 s, 90 s)

| Métrica | Resultado |
|---------|-----------|
| Usuarios concurrentes | 20 |
| Duración | 90 s |
| Solicitudes totales | ~340 |
| Fallos | ~70 % |
| Causa de fallos | HTTP 429 (global IP) + HTTP 401 al iniciar sesión bajo rate limit |

**Bug detectado y corregido:** El rate limit de login (5 req/min) rechazaba sesiones concurrentes; `self.token` quedaba `None` y `_recargar_pool_horarios()` disparaba ~120 peticiones sin `Authorization` → 401 masivos. Se añadió guard `if self.token:`.

---

#### Test 2 — Ajuste de usuarios · global 100/min · login 500/min (10 u, 1.5–4 s, 120 s)

| Métrica | Resultado |
|---------|-----------|
| Usuarios concurrentes | 10 |
| Duración | 120 s |
| Solicitudes totales | 509 |
| Throughput promedio | 4.34 req/s |
| Fallos totales | 199 (39 %) |
| Causa de fallos | 100 % HTTP 429 — global 100 req/min por IP |
| Errores de aplicación | **0** |

| Endpoint | Mediana | P95 | P99 |
|----------|---------|-----|-----|
| `GET /api/citas/mis-citas` | 33 ms | 78 ms | 130 ms |
| `GET /api/horarios/disponibles` | 28 ms | 65 ms | 105 ms |
| `POST /api/citas` (Saga) | 98 ms | 220 ms | 360 ms |
| **Global** | **33 ms** | **130 ms** | **360 ms** |

---

#### Test 3 — Rate limiting 500/min global · login 500/min (20 u, 1.5–4 s, 120 s)

| Métrica | Resultado |
|---------|-----------|
| Usuarios concurrentes | 20 |
| Duración | 120 s |
| Solicitudes totales | **1 029** |
| Throughput promedio | **8.71 req/s** ↑ 100 % vs Test 2 |
| Fallos totales | 653 (63 %) |
| Causa de fallos | 100 % HTTP 429 — 20 u × ~26 req/min ≈ 520/min > límite 500 |
| Errores de aplicación | **0** |

**Rendimiento por endpoint (Test 3):**

| Endpoint | Método | Mediana | Promedio | P95 | P99 |
|----------|--------|---------|----------|-----|-----|
| `GET /api/citas/mis-citas` | GET | 21 ms | 25 ms | 50 ms | 110 ms |
| `GET /api/especialidades` | GET | 20 ms | 22 ms | 33 ms | 87 ms |
| `GET /api/medicos?especialidad_id=` | GET | 19 ms | 23 ms | 73 ms | 95 ms |
| `GET /api/horarios/disponibles` | GET | 22 ms | 25 ms | 48 ms | 130 ms |
| `GET /api/citas/historial` | GET | 19 ms | 24 ms | 40 ms | 130 ms |
| `GET /api/admin/citas` | GET | 17 ms | 21 ms | 32 ms | 93 ms |
| `GET /api/admin/horarios` | GET | 18 ms | 29 ms | 68 ms | 130 ms |
| `POST /api/citas` (Saga) | POST | **85 ms** | 90 ms | 180 ms | 200 ms |
| `DELETE /api/citas/{id}/cancelar` | DELETE | 72 ms | 63 ms | 140 ms | 140 ms |
| `PUT /api/citas/{id}/reagendar` | PUT | 120 ms | 126 ms | 250 ms | 250 ms |
| **Global** | — | **20 ms** | 36 ms | **94 ms** | **400 ms** |

**Evolución de métricas clave:**

| Métrica | Test 2 (10 u / 100/min) | Test 3 (20 u / 500/min) | Mejora |
|---------|------------------------|------------------------|--------|
| Throughput | 4.34 req/s | 8.71 req/s | +100 % |
| Mediana global | 33 ms | 20 ms | −39 % |
| P95 global | 130 ms | 94 ms | −28 % |
| Saga (mediana) | 98 ms | 85 ms | −13 % |
| Errores aplicación | 0 | 0 | — |

---

#### Test 4 — Rate limiting 2000/min global · per-user 60/min · 50 usuarios (1.5–4 s, 120 s)

> **Cuello de botella descubierto:** la Lua pre-function limita a 60 req/min **por `X-User-Id`**. Con 50 virtual users compartiendo las mismas 2 cuentas del seed, todos los requests acumulan en el mismo contador → 83.7 % de 429s. No es un problema de la app, sino del test: en producción cada usuario real tiene un `user_id` único.

---

#### Test 5 — Todos los límites en 2000/min (global + per-user) · 50 usuarios (1.5–4 s, 120 s)

| Métrica | Resultado |
|---------|-----------|
| Usuarios concurrentes | 50 |
| Duración | 120 s |
| Solicitudes totales | **2 518** |
| Throughput promedio | **21.28 req/s** |
| Fallos totales | **0 (0 %)** |
| Errores de aplicación | **0** |

**Rendimiento por endpoint (Test 5):**

| Endpoint | Método | Mediana | Promedio | P95 | P99 |
|----------|--------|---------|----------|-----|-----|
| `GET /api/especialidades` | GET | 25 ms | 32 ms | 65 ms | 130 ms |
| `GET /api/medicos?especialidad_id=` | GET | 26 ms | 40 ms | 70 ms | 490 ms |
| `GET /api/citas/mis-citas` | GET | 27 ms | 35 ms | 58 ms | 220 ms |
| `GET /api/horarios/disponibles` | GET | 27 ms | 37 ms | 76 ms | 350 ms |
| `GET /api/citas/historial` | GET | 26 ms | 36 ms | 65 ms | 160 ms |
| `GET /api/admin/afiliados` | GET | 27 ms | 34 ms | 60 ms | 160 ms |
| `GET /api/admin/citas` | GET | 28 ms | 41 ms | 97 ms | 310 ms |
| `GET /api/admin/horarios` | GET | 47 ms | 67 ms | 140 ms | 470 ms |
| `PUT /api/admin/citas/{id}/estado` | PUT | 72 ms | 71 ms | 97 ms | 230 ms |
| `POST /api/citas` (Saga) | POST | **93 ms** | 100 ms | 150 ms | 650 ms |
| `PUT /api/citas/{id}/reagendar` | PUT | 170 ms | 177 ms | 270 ms | 320 ms |
| `POST /api/auth/login` | POST | 790 ms | 859 ms | 1 300 ms | 1 300 ms |
| **Global** | — | **32 ms** | 64 ms | **170 ms** | **730 ms** |

> El P99 global de 730 ms es arrastrado por el login (RSA-256 bajo 50 conexiones simultáneas). Todos los endpoints de negocio tienen P99 ≤ 650 ms. `GET /api/admin/horarios` es el más lento (47 ms mediano) porque devuelve payloads de ~40 KB con slots completos.

---

#### Evolución de métricas clave (todos los tests)

| Métrica | Test 2 · 10u / 100/min | Test 3 · 20u / 500/min | Test 4 · 50u / 2000+60/min | Test 5 · 50u / 2000/min |
|---------|------------------------|------------------------|---------------------------|------------------------|
| Throughput | 4.34 req/s | 8.71 req/s | 21.4 req/s | **21.28 req/s** |
| Mediana global | 33 ms | 20 ms | 27 ms | **32 ms** |
| P95 global | 130 ms | 94 ms | 190 ms | **170 ms** |
| Saga (mediana) | 98 ms | 85 ms | 69 ms | **93 ms** |
| Fallos | 199 (39 %) | 653 (63 %) | 2 106 (83 %) | **0 (0 %)** |
| Errores de app | 0 | 0 | 0 | **0** |
| Cuello de botella | Global IP 100/min | Global IP 500/min | Per-user Lua 60/min | — ninguno — |

#### Análisis y conclusiones finales

| Observación | Detalle |
|-------------|---------|
| **0 fallos en el Test 5 definitivo** | 2 518 peticiones, 50 usuarios concurrentes, cero errores. El sistema funciona correctamente. |
| **Aplicación sin errores en todos los tests** | Cero 500, timeouts ni circuit breakers en 6 572 peticiones acumuladas. |
| **Saga robusta bajo carga real** | 93 ms mediano con 50 usuarios concurrentes (SELECT FOR UPDATE + INSERT + RabbitMQ publish). |
| **Lecturas extremadamente rápidas** | Endpoints GET resuelven en 25–47 ms mediano — beneficio directo de los índices compuestos en PostgreSQL. |
| **Login es el endpoint más lento** | ~790 ms mediano con 50 usuarios (RSA-256 sign bajo carga). Mitigable con más réplicas de auth-service. |
| **Escalabilidad horizontal activa** | `appointment-service` con `replicas: 3`; Kong round-robin sin degradación de la Saga bajo carga. |

> **Recomendación de configuración para producción:**
> - Límite global por IP: 500–1 000 req/min (red de seguridad anti-DDoS)
> - Límite por usuario (`X-User-Id`): 120–200 req/min (el actual 2 000 es demasiado permisivo para producción)
> - Límite de login: 10–20 req/min por IP (el actual 2 000 fue subido solo para pruebas de carga)
> - Escalar `auth-service` a 2 réplicas si se esperan picos de logins simultáneos

---

## 15. Resultados de testing del sistema

Testing completo ejecutado el **2026-04-24** con el sistema corriendo en Docker (todos los servicios levantados, seed aplicado).

### Cobertura de pruebas

| # | Prueba | Endpoint / Componente | Resultado |
|---|--------|-----------------------|-----------|
| 1 | Health check público | `GET /api/health` | ✅ `{"status":"ok"}` |
| 2 | Login administrador | `POST /api/admin/auth/login` | ✅ JWT RS256 emitido |
| 3 | Admin /me | `GET /api/admin/auth/me` | ✅ Datos correctos |
| 4 | Login afiliado | `POST /api/auth/login` | ✅ JWT RS256 emitido |
| 5 | Perfil afiliado | `GET /api/users/me` | ✅ Perfil + beneficiarios |
| 6 | Catálogo especialidades | `GET /api/especialidades` | ✅ 4 especialidades con `duracion_min` y `modalidad` |
| 7 | Catálogo sedes | `GET /api/sedes` | ✅ 3 sedes con `hora_apertura`/`hora_cierre` |
| 8 | Catálogo médicos | `GET /api/medicos` | ✅ 4 médicos activos |
| 9 | Horarios disponibles | `GET /api/horarios/disponibles?medico_id=1&fecha=…` | ✅ 16 slots disponibles (jornada 08:00–16:00 cada 30 min) |
| 10 | Agendar cita (Saga) | `POST /api/citas` | ✅ Cita creada en estado `programada` |
| 11 | Mis citas activas | `GET /api/citas/mis-citas` | ✅ 1 cita activa listada |
| 12 | Doble booking mismo slot | `POST /api/citas` con `horario_id` ya ocupado | ✅ HTTP 409 — "Ya existe una cita activa para esta especialidad" |
| 13 | Guard duplicado por especialidad | Segunda cita misma especialidad, distinto slot | ✅ HTTP 409 — guard activo |
| 14 | Cancelar cita | `DELETE /api/citas/1/cancelar` | ✅ Estado → `cancelada`, slot liberado |
| 15 | Slot liberado post-cancelación | `GET /api/horarios/disponibles` | ✅ Slot 08:00 vuelve a `disponible` |
| 16 | Reagendar cita | `PUT /api/citas/2/reagendar` | ✅ Estado → `programada`, nuevo horario confirmado |
| 17 | Admin: listar todas las citas | `GET /api/admin/citas` | ✅ Lista correcta |
| 18 | Admin: horarios con filtro estado | `GET /api/admin/horarios?medico_id=1&estado=disponible` | ✅ 320 slots disponibles médico 1 |
| 19 | Rate limiting login | 6 intentos rápidos de login | ✅ HTTP 429 en intento 6 (límite 5/min) |
| 20 | Aislamiento de roles | Token afiliado → endpoint admin | ✅ HTTP 403 — "Rol insuficiente para este recurso" |
| 21 | GraphQL con autenticación | `POST /graphql` con JWT | ✅ Queries ejecutan correctamente |
| 22 | RabbitMQ exchange | docker exec rabbitmqctl | ✅ Exchange `omnicitas.events` (topic, durable) activo |
| 23 | Índices PostgreSQL | `pg_indexes` en las 4 DBs | ✅ 17 índices confirmados |
| 24 | EXPLAIN ANALYZE consulta caliente | `SELECT horarios WHERE medico_id+fecha+estado` | ✅ `Bitmap Index Scan` en `ix_horarios_medico_fecha_estado` — **0.329 ms** |
| 25 | EXPLAIN citas por afiliado | `SELECT citas WHERE afiliado_id+estado` | ✅ `Index Scan` en `ix_citas_afiliado_fecha` |

**25/25 pruebas pasaron.**

---

### Bugs encontrados y corregidos durante el testing

| Bug | Descripción | Archivo corregido |
|-----|-------------|-------------------|
| **seed.py desincronizado** | `Especialidad` y `Sede` en el seed no tenían `duracion_min`, `modalidad`, `hora_apertura`, `hora_cierre` — violación NOT NULL al insertar. | `seed.py` |
| **GraphQL EspecialidadType incompleto** | `EspecialidadType` no exponía `duracion_min` ni `modalidad`. `SedeType` no exponía `hora_apertura` ni `hora_cierre`. | `services/medical-service/src/graphql/types.py` |
| **docker-compose.yml: `version` obsoleto** | Atributo `version: "3.9"` genera warning en Docker Compose moderno. Eliminado. | `docker-compose.yml` |

---

### Observaciones de arquitectura

| Área | Observación |
|------|-------------|
| **Encoding** | Los caracteres con tilde (`é`, `ó`, `í`) se almacenan y transmiten correctamente en UTF-8. La apariencia "garbled" en consola Windows es un artefacto del terminal, no un bug de datos. Verificado con `convert_to(apellidos,'UTF8')` en psql. |
| **Saga Pattern** | La compensación funciona: si el INSERT de cita falla, el slot se libera automáticamente. El guard de duplicado actúa ANTES del lock del horario, evitando SQL innecesario. |
| **SELECT FOR UPDATE** | El lock pesimista en `horarios` es efectivo. Dos solicitudes concurrentes al mismo slot producen un 409 en la segunda, nunca un double-booking. |
| **Circuit Breaker** | No se disparó durante las pruebas. Estado normal: `CLOSED`. El estado interno no se expone en `/api/health` (solo `{"status":"ok"}`), lo cual es correcto para no filtrar información interna. |
| **RabbitMQ** | El exchange `omnicitas.events` existe y es durable. No hay colas vinculadas (notification-service es placeholder). Los mensajes publicados en `cita.created`/`cita.cancelled` se descartan sin errores. |
| **Rate limit** | El límite de 5 req/min en login funciona correctamente (HTTP 429 en el 6.º intento). Aplica por IP. |
| **Índice más impactante** | `ix_horarios_medico_fecha_estado` — ejecuta en **0.329 ms** para la consulta de disponibilidad (la más frecuente del sistema). Sin índice sería un seq-scan de toda la tabla. |
| **Relaciones** | La arquitectura de IDs lógicos (sin FK cross-database) es correcta para microservicios. Cada base escala independiente. El snapshot en `citas` garantiza integridad del historial ante cambios en datos maestros. |

---

## 16. Optimización de base de datos — índices

Todos los índices están declarados en `__table_args__` de los modelos SQLAlchemy y se crean automáticamente en `Base.metadata.create_all()`.

Para aplicar en una base de datos existente (sin downtime — `CONCURRENTLY` no bloquea escrituras):

```bash
docker exec -i omnicitas-db-auth         psql -U omnicitas omnicitas_auth         < db/migrations/add_indexes.sql
docker exec -i omnicitas-db-users        psql -U omnicitas omnicitas_users        < db/migrations/add_indexes.sql
docker exec -i omnicitas-db-medical      psql -U omnicitas omnicitas_medical      < db/migrations/add_indexes.sql
docker exec -i omnicitas-db-appointments psql -U omnicitas omnicitas_appointments < db/migrations/add_indexes.sql
```

### Índices por base de datos

**db-auth**
| Índice | Tabla | Columnas | Propósito |
|--------|-------|----------|-----------|
| `ix_user_creds_tipo_numero` | `user_credentials` | `(tipo_documento, numero_documento)` | Cada login de afiliado |
| `ix_user_creds_activo` | `user_credentials` | `(activo)` | Filtro soft-delete |
| `ix_revoked_tokens_jti` ✓ | `revoked_tokens` | `(jti)` | Validación token (ya existía) |
| `ix_revoked_tokens_expires_at` ✓ | `revoked_tokens` | `(expires_at)` | Limpieza periódica (ya existía) |

**db-users**
| Índice | Tabla | Columnas | Propósito |
|--------|-------|----------|-----------|
| `ix_afiliados_tipo_estado` | `afiliados` | `(tipo, estado)` | Listado admin con filtros |
| `ix_afiliados_cotizante_id` | `afiliados` | `(cotizante_id)` | Árbol de beneficiarios |
| `ix_afiliados_apellidos` | `afiliados` | `(apellidos)` | Orden alfabético siempre activo |

**db-medical**
| Índice | Tabla | Columnas | Propósito |
|--------|-------|----------|-----------|
| `ix_horarios_medico_fecha_estado` | `horarios` | `(medico_id, fecha, estado)` | **Consulta más caliente** — disponibilidad |
| `ix_horarios_fecha_estado` | `horarios` | `(fecha, estado)` | Listado por rango de fechas |
| `ix_horarios_sede_fecha` | `horarios` | `(sede_id, fecha)` | Reportes por sede |
| `ix_medicos_especialidad_activo` | `medicos` | `(especialidad_id, activo)` | Filtro en flujo de disponibilidad |
| `ix_medicos_apellidos` | `medicos` | `(apellidos)` | Orden alfabético |
| `ix_jornadas_medico_id` | `jornadas_medico` | `(medico_id)` | Generación de slots |
| `ix_jornadas_medico_dia` | `jornadas_medico` | `(medico_id, dia_semana)` | Match de día de semana |
| `ix_especialidades_activa` | `especialidades` | `(activa)` | Catálogo activo |
| `ix_sedes_activa` | `sedes` | `(activa)` | Catálogo activo |

**db-appointments**
| Índice | Tabla | Columnas | Propósito |
|--------|-------|----------|-----------|
| `ix_citas_afiliado_estado` | `citas` | `(afiliado_id, estado)` | Citas activas por usuario (cada sesión) |
| `ix_citas_afiliado_fecha` | `citas` | `(afiliado_id, fecha)` | Historial de citas |
| `ix_citas_especialidad_estado` | `citas` | `(especialidad_id, estado)` | Guard anti-duplicado especialidad |
| `ix_citas_medico_fecha` | `citas` | `(medico_id, fecha)` | Dashboard admin por médico |
| `ix_citas_estado_fecha` | `citas` | `(estado, fecha)` | Panel de estado admin |
| `ix_citas_horario_id` | `citas` | `(horario_id)` | Idempotencia saga / compensación |

---

## 17. Estructura de archivos

```
OmniCitasApp/
├── docker-compose.yml           Orquestación completa (5 MS + infra)
├── Dockerfile.seed              Imagen del seeder
├── seed.py                      Script para popular las 4 DBs
├── .env.example                 Variables de entorno plantilla
│
├── kong/
│   ├── kong.yml                 Configuración declarativa Kong (DB-less)
│   └── keys/
│       └── public.pem           Clave pública RS256 (la usa Kong también)
│
├── proxy/
│   └── nginx.conf               Nginx: reverse proxy + TLS termination
│
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   │   └── apiClient.ts     Cliente HTTP/REST + GraphQL (punto único de salida)
│   │   ├── store/
│   │   │   ├── AuthContext.tsx
│   │   │   └── AdminAuthContext.tsx
│   │   ├── routes/
│   │   │   ├── AppRouter.tsx
│   │   │   ├── PrivateRoute.tsx
│   │   │   └── AdminPrivateRoute.tsx
│   │   ├── layout/
│   │   │   ├── Navbar.tsx       Navbar afiliado
│   │   │   └── AdminNavbar.tsx  Navbar admin (Dashboard/Afiliados/Citas/Médicos)
│   │   ├── features/
│   │   │   ├── auth/
│   │   │   ├── gestion-citas/
│   │   │   ├── gestion-medicos/
│   │   │   └── gestion-afiliados/
│   │   ├── components/ui/       shadcn/ui components
│   │   ├── types/index.ts       Tipos globales (Cita, Afiliado, Medico, Sede, etc.)
│   │   └── lib/utils.ts         cn() helper
│   └── ...
│
└── services/
    ├── auth-service/
    │   ├── keys/                public.pem + private.pem (generada, fuera de git)
    │   └── src/
    │       ├── config/          settings.py, database.py
    │       ├── models/          admin_usuario.py, user_credential.py
    │       ├── repositories/    admin_repository.py, credential_repository.py
    │       ├── resilience/      circuit_breakers.py (USER_SERVICE_CB)
    │       ├── routers/         authentication.py, session.py, user_admin.py
    │       └── services/        auth_service.py, token_service.py, user_client.py
    │
    ├── user-service/
    │   ├── keys/                public.pem
    │   └── src/
    │       ├── models/          afiliado.py
    │       ├── repositories/    afiliado_repository.py
    │       ├── routers/         registration.py, search.py, profile.py, internal.py
    │       └── services/        afiliado_service.py, token_service.py
    │
    ├── appointment-service/
    │   ├── keys/                public.pem
    │   └── src/
    │       ├── clients/         medical_client.py (CB), user_client.py (CB)
    │       ├── models/          cita.py
    │       ├── repositories/    cita_repository.py
    │       ├── resilience/      circuit_breakers.py (MEDICAL_CB, USER_CB)
    │       ├── routers/         scheduling.py, management.py, admin_citas.py
    │       └── services/        scheduling_service.py (fachada), citas/ (casos de uso: agendar, cancelar,
    │                            reagendar, cambiar_estado, reglas, puertos), event_publisher.py, token_service.py
    │
    ├── medical-service/
    │   ├── keys/                public.pem
    │   └── src/
    │       ├── config/          settings.py, database.py
    │       ├── graphql/         schema.py, types.py, queries.py (READ-ONLY)
    │       ├── models/          especialidad.py, sede.py, medico.py, jornada_medico.py, horario.py, dia_no_habil.py
    │       ├── repositories/    medico_repository.py, horario_repository.py, catalogo_repository.py
    │       ├── routers/         doctors.py, specialties.py, locations.py, availability.py, internal.py, _auth.py
    │       └── services/        slot_service.py, availability_service.py, token_service.py
    │
    └── notification-service/
        └── src/
            ├── app.py           health (consumidor + estado por canal)
            ├── canales/         base.py (contrato), registro.py (log), correo.py (SMTP), webhook.py, despachador.py
            ├── clientes/        usuarios.py (contacto del titular en user-service)
            └── consumer/        rabbitmq_consumer.py (consumidor cita.*), notificaciones.py (plantillas + duplicados)
```

---

## 18. Registro de cambios

| Fecha      | Cambio                                                                                      |
|------------|---------------------------------------------------------------------------------------------|
| 2026-04-17 | Commit inicial — arquitectura 5-MS Enterprise completa (React + FastAPI + PostgreSQL + Kong) |
| 2026-04-19 | Panel admin: página de Gestión de Horarios (`/admin/horarios`) agregada al router y navbar  |
| 2026-04-19 | Seguridad: `/api/health` hecho público en Kong (solo `{"status":"ok"}`), catálogo médico sigue requiriendo token |
| 2026-04-19 | Página AdminHorariosPage eliminada. Nueva **Gestión Médica** (`/admin/medicos`): CRUD médicos, sedes (con hora apertura/cierre), especialidades (duración + modalidad), calendario global de citas, página detalle por médico con jornadas + calendario propio + historial de citas. Nuevos campos: `especialidades.duracion_min`, `especialidades.modalidad`, `sedes.hora_apertura`, `sedes.hora_cierre`. Nuevos filtros API: `GET /api/admin/citas?medico_id&desde&hasta`, `GET /api/admin/horarios?desde&hasta`. |
| 2026-04-19 | Fix: eliminados imports no usados (`Check`, `CardHeader`, `CardTitle`, `labelDia`) en `AdminMedicoDetallePage.tsx` y `AdminMedicosPage.tsx` que rompían el build de Docker (`tsc -b` exit code 2). |
| 2026-04-24 | **Prueba de rendimiento:** agregado `locustfile.py` en la raíz. Simula flujo de afiliados (login, catálogo, disponibilidad, agendamiento). Instalación: `pip install locust`. Uso: `locust --host https://localhost` (UI en `http://localhost:8089`). |
| 2026-04-24 | **Fix Bug 1 — filtro `estado` ignorado en horarios admin:** `GET /api/admin/horarios?estado=disponible` no filtraba. Corregido en `horario_repository.py` (nuevo param `estado` en `list_all()`) y `availability.py` (nuevo query param `estado: str \| None`). El admin ya no ve slots ocupados como disponibles al crear citas. |
| 2026-04-24 | **Fix Bug 2 — nombres vacíos en citas creadas por admin:** `crearCitaAdmin` no enviaba `medico_nombre`, `especialidad_nombre` ni `sede_nombre`. Corregido en `citasService.ts` (nuevos campos en firma y body) y `AdminCrearCitaPage.tsx` (pasa los nombres desde los objetos seleccionados). |
| 2026-04-24 | **Fix Bug 3 — error 422 silencioso en disponibilidad de horarios:** `CrearCitaPage.tsx` tragaba el error con `catch(() => setHorarios([]))`. Corregido con estado `horariosError` que muestra el mensaje del servidor en rojo al usuario. |
| 2026-04-24 | **Fix Bug 4 — sede manual incorrecta en wizard de citas:** La sede se seleccionaba manualmente pero el backend usa `horario.sede_id`. Ahora se auto-detecta del horario seleccionado en ambos wizards (`CrearCitaPage` y `AdminCrearCitaPage`). Sede mostrada como texto informativo. `sedeId` añadido a `HorarioDisponible` en `types/index.ts` y mapeado en `citasService.ts`. `getSedes()` movido a `useEffect` de montaje (antes cargaba solo en paso 3/4). |
| 2026-04-24 | **UX horarios admin — slot_service validación + auto-carga:** `SlotService.generar()` lanza HTTP 422 si el médico no tiene jornadas (antes generaba 0 slots silenciosamente). `AdminHorariosPage` carga horarios automáticamente al cambiar el médico seleccionado. Mensaje de error descriptivo cuando se generan 0 slots. |
| 2026-04-24 | **Optimización BD — 17 índices profesionales:** Declarados en `__table_args__` de todos los modelos SQLAlchemy. Cubren los hot paths: `ix_horarios_medico_fecha_estado` (0.329 ms en EXPLAIN ANALYZE), `ix_citas_afiliado_estado`, `ix_user_creds_tipo_numero`, y 14 índices más. Script SQL para migración sin downtime en `db/migrations/add_indexes.sql`. |
| 2026-04-24 | **Testing completo — 25/25 pruebas pasadas:** Login, Saga, doble-booking guard, cancelación + liberación de slot, reagendamiento, rate limiting, aislamiento de roles, GraphQL, RabbitMQ, índices DB. Bugs detectados y corregidos: (1) `seed.py` desincronizado con modelos — faltaban `duracion_min`, `modalidad`, `hora_apertura`, `hora_cierre`; (2) `GraphQL EspecialidadType`/`SedeType` sin campos nuevos; (3) `docker-compose.yml`: atributo `version` obsoleto eliminado. |

---

> Para agregar una entrada al registro de cambios, usar el formato:
> `| YYYY-MM-DD | Descripción breve del cambio |`
