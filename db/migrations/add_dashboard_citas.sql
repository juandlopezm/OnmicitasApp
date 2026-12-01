-- =============================================================================
-- OmniCitas — Datos de la cita para el dashboard de indicadores (ADR-0001)
--
-- appointment-service crea estas columnas y completa los datos al arrancar
-- (init_db y completar_edades); este script es para aplicarlas a mano.
-- Es idempotente. Antes de los UPDATE: respaldo, ensayo con ROLLBACK y
-- confirmar el ambiente al que se está conectado.
--
-- DATABASE: omnicitas_appointments  (appointment-service)
-- =============================================================================

-- Edad del paciente el día de la cita (snapshot al agendar)
ALTER TABLE citas ADD COLUMN IF NOT EXISTS paciente_edad INTEGER;
-- Cuándo se canceló (UTC)
ALTER TABLE citas ADD COLUMN IF NOT EXISTS cancelada_en TIMESTAMP;
-- Veces que se reagendó
ALTER TABLE citas ADD COLUMN IF NOT EXISTS reagendamientos INTEGER NOT NULL DEFAULT 0;

-- Canceladas anteriores: actualizado_en es la mejor aproximación disponible
UPDATE citas SET cancelada_en = actualizado_en
WHERE estado = 'cancelada' AND cancelada_en IS NULL;

-- Reagendamientos anteriores, contados desde el outbox (un evento por reagendamiento)
UPDATE citas c SET reagendamientos = r.veces
FROM (
    SELECT (payload::json ->> 'id')::int AS cita_id, COUNT(*) AS veces
    FROM eventos_pendientes
    WHERE routing_key = 'cita.rescheduled'
    GROUP BY 1
) r
WHERE c.id = r.cita_id;

-- paciente_edad de las citas anteriores necesita la fecha de nacimiento, que
-- vive en otra base (omnicitas_users): la completa appointment-service al
-- arrancar consultando user-service.

-- Verificación
SELECT column_name, data_type FROM information_schema.columns
WHERE table_name = 'citas' AND column_name IN ('paciente_edad', 'cancelada_en', 'reagendamientos');
