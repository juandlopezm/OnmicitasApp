-- =============================================================================
-- OmniCitas — Lista de espera (ADR-0002)
--
-- appointment-service crea estas tablas al arrancar (init_db); este script es
-- para crearlas a mano. Es idempotente.
--
-- DATABASE: omnicitas_appointments  (appointment-service)
-- =============================================================================

CREATE TABLE IF NOT EXISTS solicitudes_espera (
    id                  SERIAL PRIMARY KEY,
    afiliado_id         INTEGER      NOT NULL,           -- titular (a quien se avisa)
    beneficiario_id     INTEGER,                         -- paciente, si no es el titular
    paciente_nombre     VARCHAR(200),
    especialidad_id     INTEGER      NOT NULL,
    especialidad_nombre VARCHAR(100),
    medico_id           INTEGER,                         -- preferencia opcional
    medico_nombre       VARCHAR(200),
    sede_id             INTEGER,                         -- preferencia opcional
    sede_nombre         VARCHAR(100),
    desde               DATE         NOT NULL,
    hasta               DATE         NOT NULL,
    prioridad           INTEGER      NOT NULL DEFAULT 0, -- 0 normal, 1 alta, 2 urgente
    estado              VARCHAR(20)  NOT NULL DEFAULT 'activa',
    motivo_cierre       VARCHAR(200),
    cita_id             INTEGER,
    creado_por          VARCHAR(20)  NOT NULL DEFAULT 'paciente',
    creado_en           TIMESTAMP    NOT NULL,
    actualizado_en      TIMESTAMP    NOT NULL
);

-- Una solicitud ACTIVA por paciente y especialidad
CREATE UNIQUE INDEX IF NOT EXISTS uq_espera_activa_titular
    ON solicitudes_espera (afiliado_id, especialidad_id)
    WHERE estado = 'activa' AND beneficiario_id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_espera_activa_beneficiario
    ON solicitudes_espera (beneficiario_id, especialidad_id)
    WHERE estado = 'activa' AND beneficiario_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_espera_estado_especialidad
    ON solicitudes_espera (estado, especialidad_id, prioridad, creado_en);
CREATE INDEX IF NOT EXISTS ix_espera_afiliado ON solicitudes_espera (afiliado_id);

CREATE TABLE IF NOT EXISTS ofertas_cupo (
    id            SERIAL PRIMARY KEY,
    solicitud_id  INTEGER      NOT NULL REFERENCES solicitudes_espera (id),
    horario_id    INTEGER      NOT NULL,
    token_hash    VARCHAR(64)  NOT NULL UNIQUE,          -- SHA-256 del token; el token no se guarda
    estado        VARCHAR(20)  NOT NULL DEFAULT 'pendiente',
    fecha         DATE         NOT NULL,
    hora_inicio   TIME         NOT NULL,
    hora_fin      TIME         NOT NULL,
    medico_id     INTEGER      NOT NULL,
    medico_nombre VARCHAR(200),
    sede_id       INTEGER      NOT NULL,
    sede_nombre   VARCHAR(100),
    enviada_en    TIMESTAMP    NOT NULL,
    vence_en      TIMESTAMP    NOT NULL,                 -- UTC
    respondida_en TIMESTAMP,
    cita_id       INTEGER
);

-- Un horario nunca se ofrece dos veces a la misma solicitud; como mucho una pendiente por solicitud
CREATE UNIQUE INDEX IF NOT EXISTS uq_oferta_solicitud_horario ON ofertas_cupo (solicitud_id, horario_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_oferta_pendiente_por_solicitud
    ON ofertas_cupo (solicitud_id) WHERE estado = 'pendiente';
CREATE INDEX IF NOT EXISTS ix_oferta_horario_estado ON ofertas_cupo (horario_id, estado);
CREATE INDEX IF NOT EXISTS ix_oferta_estado_vence ON ofertas_cupo (estado, vence_en);

-- Candado de réplica única del asignador
CREATE TABLE IF NOT EXISTS tareas_control (
    nombre           VARCHAR(50) PRIMARY KEY,
    ultima_ejecucion TIMESTAMP
);
INSERT INTO tareas_control (nombre) VALUES ('asignador_lista_espera') ON CONFLICT (nombre) DO NOTHING;
