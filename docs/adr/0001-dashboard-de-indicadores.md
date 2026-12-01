# ADR-0001: Dashboard de indicadores en tiempo real

**Estado:** Aceptado
**Fecha:** 2026-11-30
**Decisores:** Líder técnico del proyecto (dueño del producto)

## Contexto

La administración necesita ver en una pantalla el estado del servicio: afiliados
(por edad, género, ciudad), citas (por estado, especialidad, sede, médico, mes),
inasistencia, ocupación de la agenda y oportunidad de la cita, y que la pantalla
se actualice sola cuando algo cambia ("tiempo real").

Fuerzas en juego:

- **Arquitectura de microservicios con base por servicio.** Los datos del
  dashboard viven en tres bases: afiliados en `user-service`, citas en
  `appointment-service`, horarios en `medical-service`. Ningún servicio lee la
  base de otro.
- **Cruces entre dominios.** "Citas por edad del paciente" necesita la cita
  (appointment) y la fecha de nacimiento (user).
- **Réplicas.** `appointment-service` corre con 3 réplicas: cualquier mecanismo
  de tiempo real debe funcionar sin importar a qué réplica llegue el navegador.
- **Infraestructura existente.** PostgreSQL, RabbitMQ (exchange `omnicitas.events`
  con outbox transaccional) y Kong. El equipo domina Python/FastAPI.
- **Volumen.** Una IPS mediana: miles a cientos de miles de citas por año.
- **Restricción explícita:** no agregar infraestructura que no aporte un
  beneficio medible hoy.

## Decisión

1. **Cada servicio calcula los indicadores de sus propios datos** con consultas
   de agregación en SQL (`GROUP BY` en la base, no bucles en Python) y los expone
   en un endpoint de solo lectura para administradores:

   | Endpoint | Servicio | Contenido |
   |----------|----------|-----------|
   | `GET /api/admin/estadisticas/afiliados` | user-service | afiliados por tipo, estado, género, edad, ciudad, nuevos por mes, cobertura de contacto |
   | `GET /api/admin/estadisticas/citas` | appointment-service | citas por estado, mes, especialidad, sede, médico, canal, edad, día/hora; inasistencia, oportunidad, cancelaciones, reagendamientos, efecto del recordatorio |
   | `GET /api/admin/estadisticas/agenda` | medical-service | ocupación, capacidad ociosa por médico, próximo cupo por especialidad |
   | `GET /api/admin/estadisticas/stream` | appointment-service | SSE: aviso de cambios |

   Las respuestas tienen contrato tipado (modelos Pydantic, `response_model`) y
   filtros validados (rango máximo de 366 días). El frontend compone las tres
   respuestas.

2. **La edad del paciente se guarda en la cita al agendar** (`citas.paciente_edad`,
   edad cumplida el día de la cita), igual que ya se guardan los nombres
   (`paciente_nombre`, `medico_nombre`…). Las citas anteriores se completan una
   vez al arrancar consultando user-service por paciente. También se guarda
   `citas.cancelada_en` (antes solo existía `actualizado_en`, que cambia con
   cualquier modificación).

3. **Tiempo real con Server-Sent Events (SSE)** desde appointment-service. Cada
   réplica tiene **un único** sondeo en segundo plano que lee el último id de la
   tabla outbox (`eventos_pendientes`, clave primaria) cada 2 s; si cambió,
   reparte un aviso `cambio` a todos los navegadores conectados a esa réplica,
   que vuelven a pedir los indicadores. La fuente de cambios está detrás de una
   interfaz para poder reemplazarla (ver Consecuencias).

## Opciones consideradas

### 1. Dónde se calculan los indicadores

#### Opción A: cada servicio dueño de sus datos (elegida)
| Dimensión | Evaluación |
|-----------|------------|
| Complejidad | Baja: un endpoint y un repositorio de consultas por servicio |
| Costo | Ninguna pieza nueva |
| Escalabilidad | Buena hasta millones de filas con índices; luego réplica de lectura o vistas materializadas |
| Familiaridad | Alta (FastAPI + SQLAlchemy, el patrón del proyecto) |

**A favor:** respeta la propiedad de los datos; cada cifra la calcula quien la
conoce; datos siempre al día (lee la fuente).
**En contra:** el frontend hace tres peticiones; los cruces entre dominios
requieren desnormalizar (decisión 2).

#### Opción B: servicio de analítica (CQRS) alimentado por eventos
| Dimensión | Evaluación |
|-----------|------------|
| Complejidad | Alta: servicio y base nuevos, consumidores, reconstrucción histórica |
| Costo | Un servicio y una base más que operar |
| Escalabilidad | La mejor: modelo de lectura propio, sin carga en las bases transaccionales |
| Familiaridad | Media |

**A favor:** cruces libres entre dominios; no toca las bases operativas.
**En contra:** user-service y medical-service no publican eventos hoy (habría que
agregarlos); consistencia eventual; carga histórica. Sobredimensionado para el
volumen actual.

#### Opción C: consultar varias bases desde un solo lugar
Descartada: rompe la propiedad de los datos y acopla esquemas entre servicios.

### 2. Edad del paciente en las citas

| Opción | Evaluación |
|--------|------------|
| **Snapshot al agendar (elegida)** | Una columna; consulta local; coherente con los snapshots existentes. La edad "el día de la cita" es además el dato clínicamente correcto. |
| Consultar user-service en cada petición del dashboard | N llamadas o una llamada masiva por petición; latencia y acoplamiento en tiempo de ejecución; el dashboard falla si user-service cae. |
| Guardar la fecha de nacimiento en la cita | Duplica un dato personal sin necesidad (minimización, Ley 1581). |

### 3. Tiempo real

| Opción | Latencia | Piezas nuevas | Réplicas | Pruebas | Veredicto |
|--------|----------|---------------|----------|---------|-----------|
| **SSE + sondeo del outbox (elegida)** | ≤ 2 s | Ninguna | Base compartida: todas ven el mismo id | Con SQLite | Elegida |
| SSE + consumidor RabbitMQ (cola exclusiva por réplica) | ~2 s (el outbox publica cada 2 s) | Hilo consumidor y una cola por réplica | Sí | Requiere simular el broker | Para cuando otros servicios publiquen eventos |
| SSE + `LISTEN/NOTIFY` de PostgreSQL | < 100 ms | Conexión dedicada por réplica, específica del driver | Sí | No funciona en SQLite | Si se necesita latencia sub-segundo |
| Redis (caché/pub-sub) | < 100 ms | Contenedor nuevo | Sí | Requiere Redis | Si el volumen hace lentas las consultas |
| WebSockets | Igual que SSE | Protocolo bidireccional | — | — | No se necesita enviar nada desde el navegador |
| Solo refresco periódico | 30–60 s | Ninguna | Sí | Trivial | Queda como respaldo |

Detalles del SSE:

- **Autenticación por cabecera.** `EventSource` del navegador no envía la cabecera
  `Authorization`, y poner el token en la URL lo deja en los logs de Nginx y Kong.
  El frontend abre el flujo con `fetch` y lee el cuerpo como stream, con el mismo
  token de las demás peticiones; Kong lo valida como cualquier ruta de admin.
- **Duración máxima de 5 minutos.** El servidor cierra el flujo y el navegador
  reconecta, así Kong vuelve a validar el token (un token revocado o vencido no
  sigue recibiendo avisos).
- **Latido cada 15 s** (comentario SSE) para que Nginx y Kong no cierren la
  conexión por inactividad (timeouts de 60 s).
- **Sin buffering:** la ruta de Kong usa `response_buffering: false` y Nginx una
  `location` propia sin buffer; además el servicio responde `X-Accel-Buffering: no`.
- **Respaldo:** si el flujo no está disponible, el frontend refresca cada 60 s.

## Análisis de compromisos

- Se prefiere **simplicidad operativa** sobre latencia sub-segundo: para un
  tablero de gestión, 2 s es tiempo real.
- Se prefiere **leer la fuente** (consistencia inmediata) sobre un modelo de
  lectura separado (consistencia eventual) porque el volumen lo permite.
- El sondeo del outbox cuesta una consulta por clave primaria cada 2 s **por
  réplica**, no por navegador: 10 administradores conectados no multiplican la carga.
- El outbox solo registra cambios de citas. Altas de afiliados o generación de
  horarios no disparan el aviso; esos bloques se refrescan con el respaldo de 60 s.

## Definición de los indicadores

El periodo filtra por **fecha de la cita** (no por fecha de creación), en hora
de Colombia (`America/Bogota`), salvo donde se indique.

| Indicador | Definición |
|-----------|------------|
| Citas del periodo | Citas cuya fecha cae en el periodo, en cualquier estado |
| % atendidas | `completada / (completada + no_asistio)`: sobre citas ya resueltas, no sobre las futuras |
| % inasistencia | `no_asistio / (completada + no_asistio)` |
| % cancelación | `cancelada / citas del periodo` |
| Oportunidad (días) | Promedio de `fecha de la cita − fecha en que se agendó`, citas no canceladas (base del indicador de la Res. 256/2016) |
| Anticipación de cancelación | `inicio de la cita − cancelada_en`, en rangos: < 24 h, 1–3 días, > 3 días |
| Reagendamientos | Suma de `citas.reagendamientos` (contador que se incrementa al reagendar) de las citas del periodo; filtrable como el resto. El histórico se reconstruye una vez desde el outbox al crear la columna |
| Efecto del recordatorio | % inasistencia de citas resueltas con recordatorio vs sin recordatorio |
| Inasistencia repetida | Pacientes con 2 o más `no_asistio` en el periodo |
| Ocupación de agenda | `ocupado / (disponible + ocupado)` de los horarios del periodo; los bloqueados no cuentan como capacidad |
| Capacidad ociosa | Horarios ya pasados que quedaron `disponible` (ofrecidos y no usados) |
| Próximo cupo | Primer horario disponible que un paciente podría reservar hoy (respeta `CITAS_ANTICIPACION_HORAS`), por especialidad, en días desde hoy |
| Rangos de edad | 0–17, 18–29, 30–44, 45–59, 60+; sin fecha de nacimiento → "Sin dato" |

**Calidad del dato:** "% atendidas" e "inasistencia" dependen de que alguien
marque `completada` / `no_asistio`. Hoy solo lo hace el administrador a mano;
mientras no exista el portal del médico, el tablero lo advierte cuando hay
citas pasadas sin resolver.

## Consecuencias

- **Más fácil:** agregar un indicador es una consulta en el servicio dueño del
  dato; el tablero se actualiza solo sin infraestructura nueva.
- **Más difícil:** cruces nuevos entre dominios requieren decidir otra
  desnormalización (o la opción B).
- **A revisar cuando:**
  - una consulta del tablero supere ~300 ms (p95) → índices específicos, vistas
    materializadas o caché (Redis);
  - otros servicios publiquen eventos o se quiera tiempo real de afiliados y
    horarios → cambiar la fuente del SSE al consumidor de RabbitMQ (la interfaz
    ya lo permite);
  - las consultas analíticas afecten la operación → réplica de lectura de PostgreSQL;
  - aparezcan muchos cruces entre dominios → reconsiderar la opción B.

## Acciones

1. [x] `citas.paciente_edad`, `citas.cancelada_en` y `citas.reagendamientos` (+ completado de datos existentes).
2. [x] Endpoints de estadísticas en user-, appointment- y medical-service, con contrato tipado y pruebas.
3. [x] SSE en appointment-service (fuente: outbox) + rutas en Kong y Nginx.
4. [x] Pantalla de indicadores en el frontend (filtros, tarjetas, gráficas, tablas; tiempo real con respaldo).
5. [x] Documentar endpoints y parámetros en el README.
6. [x] `scripts/verificar_contrato_dashboard.py`: tipos del frontend = modelos Pydantic.
7. [ ] Verificar con PostgreSQL real (Docker) las dos funciones de fecha propias del motor
       (`_fecha_local`, `_dias_entre` en appointment-service): las pruebas corren en SQLite.
8. [ ] Portal del médico para marcar atendida / no asistió (calidad del dato de inasistencia).
