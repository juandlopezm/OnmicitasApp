-- =============================================================================
-- OmniCitas — Restricciones únicas contra duplicados
--
-- Los servicios crean estos índices solos al arrancar (init_db), PERO solo si
-- no hay duplicados previos. Si en el log aparece:
--   "[init_db] Índice <nombre> NO creado: hay N grupos de filas duplicadas"
-- usa este script: 1) lista los duplicados, 2) límpialos a mano, 3) crea el índice.
--
-- No borres nada sin cruzar antes con la otra base: horarios (omnicitas_medical)
-- y citas (omnicitas_appointments) se referencian por id sin FK.
-- Antes de cualquier UPDATE/DELETE: respaldo de las filas, ensayo con ROLLBACK
-- y confirmar en qué ambiente estás conectado.
-- =============================================================================


-- =============================================================================
-- DATABASE: omnicitas_medical  (medical-service)
-- Un médico no puede tener dos horarios que empiecen a la misma hora el mismo día.
-- =============================================================================

-- 1) Duplicados (ids de cada grupo; conserva el que tenga una cita activa en
--    omnicitas_appointments.citas.horario_id, normalmente el 'ocupado').
SELECT medico_id, fecha, hora_inicio,
       array_agg(id ORDER BY id)     AS ids,
       array_agg(estado ORDER BY id) AS estados
FROM horarios
GROUP BY medico_id, fecha, hora_inicio
HAVING COUNT(*) > 1
ORDER BY fecha, medico_id, hora_inicio;

-- 2) Limpieza (manual, por id, tras verificar contra citas):
-- BEGIN;
-- DELETE FROM horarios WHERE id IN (...) AND estado = 'disponible';
-- ROLLBACK;  -- cambiar a COMMIT cuando los conteos sean los esperados

-- 3) Índice
CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_horarios_medico_fecha_hora
    ON horarios (medico_id, fecha, hora_inicio);


-- =============================================================================
-- DATABASE: omnicitas_appointments  (appointment-service)
-- Citas activas = estado IN ('confirmada','pendiente','programada','reagendada')
-- =============================================================================

-- 1a) Un afiliado con más de una cita activa en la misma especialidad (para sí mismo)
SELECT afiliado_id, especialidad_id, array_agg(id ORDER BY id) AS ids
FROM citas
WHERE estado IN ('confirmada', 'pendiente', 'programada', 'reagendada')
  AND beneficiario_id IS NULL
GROUP BY afiliado_id, especialidad_id
HAVING COUNT(*) > 1;

-- 1b) Un beneficiario con más de una cita activa en la misma especialidad
SELECT beneficiario_id, especialidad_id, array_agg(id ORDER BY id) AS ids
FROM citas
WHERE estado IN ('confirmada', 'pendiente', 'programada', 'reagendada')
  AND beneficiario_id IS NOT NULL
GROUP BY beneficiario_id, especialidad_id
HAVING COUNT(*) > 1;

-- 1c) Un horario asignado a más de una cita activa (doble reserva)
SELECT horario_id, array_agg(id ORDER BY id) AS ids
FROM citas
WHERE estado IN ('confirmada', 'pendiente', 'programada', 'reagendada')
GROUP BY horario_id
HAVING COUNT(*) > 1;

-- 2) Resolver cada caso con el área funcional (cancelar la cita sobrante por la
--    API de admin para que también se libere su horario; no por SQL directo).

-- 3) Índices
CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_citas_activa_afiliado_especialidad
    ON citas (afiliado_id, especialidad_id)
    WHERE estado IN ('confirmada', 'pendiente', 'programada', 'reagendada')
      AND beneficiario_id IS NULL;

CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_citas_activa_beneficiario_especialidad
    ON citas (beneficiario_id, especialidad_id)
    WHERE estado IN ('confirmada', 'pendiente', 'programada', 'reagendada')
      AND beneficiario_id IS NOT NULL;

CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_citas_activa_horario
    ON citas (horario_id)
    WHERE estado IN ('confirmada', 'pendiente', 'programada', 'reagendada');
