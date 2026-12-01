# ADR-0002: Lista de espera con ofertas automáticas de cupos

**Estado:** Aceptado
**Fecha:** 2026-11-30
**Decisores:** Líder técnico del proyecto (dueño del producto)

## Contexto

Cuando un paciente no encuentra cupo, hoy se va sin cita. Al mismo tiempo se
liberan cupos que nadie aprovecha: cancelaciones (el dashboard ya mide cuántas
son de último momento), reagendamientos y horarios nuevos que genera el
administrador. Se quiere que el sistema ofrezca esos cupos, solo, a quienes
están esperando, por los canales de notificación existentes (correo, webhook →
WhatsApp), y que el paciente lo tome con un toque.

Fuerzas en juego:

- **Origen de los cupos.** Un horario queda libre por tres caminos: cancelación
  y reagendamiento (ocurren en appointment-service) y generación de horarios
  (ocurre en medical-service, que **no publica eventos**).
- **Réplicas.** appointment-service corre con 3 réplicas: un cupo no puede
  ofrecerse dos veces al mismo paciente ni repartirse de más.
- **Reglas existentes.** `CITAS_ANTICIPACION_HORAS` (24 h) impediría ofrecer un
  cupo liberado para esta tarde, que es justamente el caso más valioso.
- **Fricción.** Una oferta por WhatsApp que pide iniciar sesión pierde a la
  mayoría; la respuesta debe ser de un toque.
- **Datos personales.** El enlace no puede exponer datos ni permitir acciones
  sobre otras citas.

## Decisión

### 1. La lista de espera vive en appointment-service
Es parte del dominio de agendamiento: necesita las citas (para no ofrecer a
quien ya agendó), la Saga para crear la cita y el outbox para notificar.
Tablas nuevas en `db-appointments`:

- `solicitudes_espera`: paciente (titular y beneficiario opcional),
  especialidad, médico y sede opcionales (preferencias), rango de fechas,
  prioridad (0 normal, 1 alta, 2 urgente; solo el admin la sube), estado
  (`activa`, `atendida`, `cancelada`, `vencida`, `cerrada`), cita resultante.
  Índice único parcial: una solicitud **activa** por paciente y especialidad.
- `ofertas_cupo`: solicitud, horario, **hash** del token, estado (`pendiente`,
  `aceptada`, `rechazada`, `vencida`, `anulada`), enviada / vence / respondida.
  Únicos: un mismo horario nunca se ofrece dos veces a la misma solicitud, y una
  solicitud tiene como mucho una oferta pendiente.

### 2. Un asignador periódico pregunta por cupos libres
Cada `LISTA_ESPERA_INTERVALO_S` (60 s) **una sola réplica** (candado en base de
datos, `FOR UPDATE SKIP LOCKED` sobre una fila de control) ejecuta:

1. Vence las ofertas pasadas de tiempo y las solicitudes cuyo rango terminó.
2. Cierra las solicitudes cuyo paciente ya tiene una cita activa en esa
   especialidad (agendó por su cuenta).
3. Por cada especialidad con pacientes esperando, pide a medical-service los
   horarios libres del rango (`GET /internal/horarios/disponibles`, endpoint
   interno nuevo), desde `ahora + LISTA_ESPERA_ANTICIPACION_MIN_HORAS`.
4. Por cada horario libre, del más próximo al más lejano, elige candidatos
   compatibles (especialidad; médico, sede y fechas si los pidió) en orden de
   **prioridad y luego antigüedad**, hasta `LISTA_ESPERA_OFERTAS_SIMULTANEAS`
   ofertas pendientes por horario, y registra para cada uno el evento
   `cita.cupo_ofrecido` en el outbox, en la misma transacción que la oferta.

Así la misma pieza cubre cancelaciones, reagendamientos **y horarios nuevos**,
sin eventos nuevos en medical-service y sin perder disparos: si una vuelta
falla, la siguiente lo retoma.

### 3. Varias ofertas a la vez; gana el primero que confirma
Se ofrece cada cupo a N pacientes (por defecto 3) con un vencimiento
(`LISTA_ESPERA_MINUTOS_OFERTA`, 30 min). El primero que acepta se queda con el
cupo; a los demás se les anula la oferta. `N = 1` convierte el modelo en
"de a uno" sin cambiar código. El cupo **no se reserva** durante la oferta:
sigue visible para cualquiera (la oferta lo dice: "sujeto a disponibilidad").

### 4. Respuesta con un enlace de un solo uso, sin iniciar sesión
El mensaje lleva `APP_PUBLIC_URL/oferta/<token>`:

- Token aleatorio de 256 bits; en la base solo se guarda su **SHA-256** (quien
  lea la base no puede usar las ofertas).
- Sirve únicamente para ver **esa** oferta y aceptarla o rechazarla; vence con
  la oferta y no vale después de usarse.
- La página muestra datos mínimos (especialidad, médico, sede, fecha, hora,
  primer nombre del paciente), nunca documento, correo ni teléfono.

### 5. Aceptar crea la cita con la Saga existente, en una sola transacción
`POST /api/ofertas-cupo/{token}/aceptar` bloquea la oferta, verifica que siga
pendiente y a tiempo, la marca `aceptada` y la solicitud `atendida`, y llama a
`SchedulingService.agendar` **en la misma sesión**: la cita, el evento
`cita.created` y el cambio de la oferta se confirman juntos o no se confirma
nada. La oferta salta `CITAS_ANTICIPACION_HORAS` y el horizonte de días
(tiene su propia anticipación mínima). Si otro tomó el cupo antes, la Saga
responde 409 y la oferta sigue pendiente para que el paciente lo sepa.

## Opciones consideradas

### Cómo enterarse de los cupos libres

| Opción | Cubre horarios nuevos | Piezas nuevas | Si se pierde un disparo | Veredicto |
|--------|-----------------------|---------------|-------------------------|-----------|
| **Asignador que pregunta por cupos libres (elegida)** | Sí | Un endpoint interno | La siguiente vuelta lo retoma | Elegida |
| Reaccionar a `cita.cancelled` | No | Ninguna | Hay que reintentar con cuidado | Deja fuera la mitad de los cupos |
| Eventos de horarios desde medical-service | Sí | Outbox y publicador en medical-service | Igual que hoy en citas | Mejor latencia; para cuando medical publique eventos |

Latencia de la elegida: hasta `LISTA_ESPERA_INTERVALO_S` (60 s). Para cupos que
se liberan horas antes, un minuto es irrelevante.

### Cómo repartir el cupo

| Opción | Velocidad para llenar el cupo | Justicia con el primero de la fila | Veredicto |
|--------|-------------------------------|------------------------------------|-----------|
| **N simultáneas, gana el primero (elegida, N configurable)** | Alta | Media (prioridad decide quién recibe la oferta) | Elegida |
| De a uno, con vencimiento | Baja: con 30 min por persona, un cupo de esta tarde se pierde | Alta | Disponible con `N = 1` |
| Asignación automática sin preguntar | Máxima | — | Descartada: el paciente puede no poder ir |

### Reservar el cupo mientras la oferta está abierta

Descartado en esta versión: requiere un estado nuevo `reservado` en
medical-service, excluirlo de la disponibilidad y liberarlo al vencer. Con
varias ofertas simultáneas y vencimientos cortos, el beneficio es bajo.
Se revisa si los datos muestran muchas aceptaciones fallidas por cupo tomado.

### Responder con sesión iniciada

Descartado: añade un paso (y una contraseña) a un mensaje que llega por
WhatsApp. El token de un solo uso limita el alcance a esa oferta.

## Consecuencias

- **Más fácil:** cada cupo liberado o nuevo se ofrece solo; el dashboard puede
  medir cupos recuperados.
- **Más difícil:** hay dos tablas y un proceso periódico más que operar.
- **Orden de despliegue:** notification-service debe conocer `cita.cupo_ofrecido`
  **antes** de que appointment-service lo publique; si no, rechaza el mensaje y
  esa notificación se pierde (la oferta sigue válida en la base).
- **A revisar cuando:** medical-service publique eventos de horarios (cambiar el
  sondeo por eventos); haya muchas aceptaciones fallidas (reservar el cupo); se
  quiera "adelantar" una cita ya agendada (hoy se exige no tener cita activa en
  la especialidad); se tengan coordenadas de sedes (cercanía geográfica).

## Parámetros (`.env`)

| Variable | Por defecto | Qué controla |
|----------|-------------|--------------|
| `LISTA_ESPERA_INTERVALO_S` | 60 | Cada cuánto corre el asignador |
| `LISTA_ESPERA_OFERTAS_SIMULTANEAS` | 3 | A cuántos pacientes se ofrece cada cupo a la vez (1 = de a uno) |
| `LISTA_ESPERA_MINUTOS_OFERTA` | 30 | Cuánto dura una oferta |
| `LISTA_ESPERA_ANTICIPACION_MIN_HORAS` | 2 | No se ofrecen cupos que empiezan antes de esto |
| `LISTA_ESPERA_DIAS_MAXIMOS` | 60 | Hasta cuántos días adelante puede pedir el rango |
| `APP_PUBLIC_URL` | https://localhost | Base del enlace de la oferta |

## Entregas

1. **Backend:** modelos y migración, solicitudes (paciente y admin), endpoint
   interno de disponibilidad en medical-service, asignador, ofertas
   (ver / aceptar / rechazar), evento y plantilla en notification-service,
   rutas en Kong, pruebas.
2. **Frontend:** unirse a la lista desde "Agendar cita" cuando no hay cupos,
   "Mis solicitudes", página pública de la oferta, pantalla de administración.
3. **Dashboard:** cupos ofrecidos, aceptados, tasa de aceptación y tiempo hasta
   reasignar.

## Estado de implementación

- [x] **Entrega 1 — backend:** tablas y migración (`db/migrations/add_lista_espera.sql`),
      solicitudes (paciente y admin), `GET /internal/disponibilidad` en medical-service,
      asignador con candado de réplica única, ofertas (ver / aceptar / rechazar),
      plantilla `cita.cupo_ofrecido` en notification-service, rutas y límites en Kong,
      pruebas (incluido el contrato appointment → notification de punta a punta).
- [x] **Entrega 2 — frontend:** "Avísame si se libera un cupo" en Agendar cita (destacado
      cuando la fecha no tiene horarios), "Lista de espera" en Mis citas, página pública
      `/oferta/:token` (cuenta regresiva, aceptar / no me sirve, todos los estados) y
      `/admin/lista-espera` (orden de atención, prioridad en línea, historial de ofertas,
      anotar afiliado). El rango máximo llega de `GET /api/citas/reglas`.
- [ ] Entrega 3 — indicadores en el dashboard.
- [ ] Verificar con PostgreSQL real: `FOR UPDATE SKIP LOCKED` del candado y de las ofertas
      (en SQLite, usado en las pruebas, no tiene efecto).

## Diseño interno y deuda técnica

- **Inversión de dependencias:** `Asignador` y `OfertasService` reciben por constructor el
  catálogo de cupos (protocolo `CatalogoCupos`) y el reloj; las pruebas les pasan dobles
  sin parchar módulos, y la fuente de cupos puede cambiar (p. ej. a eventos de
  medical-service) sin tocar el asignador.
- **Reutilización sin duplicar reglas:** las validaciones del paciente se extrajeron de
  `agendar` a `validar_paciente()`; la lista de espera y el agendamiento usan la misma.
- **Deuda saldada (2026-12-01):** `SchedulingService` concentraba agendar, cancelar,
  reagendar, cambio de estado y las reglas de tiempo, e importaba los clientes HTTP como
  módulos concretos. Se partió en casos de uso (`src/services/citas/`), uno por archivo,
  con sus dependencias inyectadas (contratos `CatalogoMedico` y `DirectorioUsuarios`);
  las reglas de tiempo y el único reloj quedaron en `citas/reglas.py`. `SchedulingService`
  queda como fachada sin reglas. Se hizo en un cambio propio: las mismas pruebas de antes
  validan que el comportamiento no cambió.
