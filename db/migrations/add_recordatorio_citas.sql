-- =============================================================================
-- OmniCitas — Marca de recordatorio enviado en las citas
--
-- appointment-service agrega esta columna solo al arrancar (init_db); este
-- script es para aplicarla a mano. Es idempotente.
--
-- NULL = recordatorio pendiente. Las citas activas que ya existan y empiecen
-- dentro de las próximas RECORDATORIO_HORAS_ANTES (24 h) recibirán su
-- recordatorio en la primera revisión tras el despliegue.
--
-- DATABASE: omnicitas_appointments  (appointment-service)
-- =============================================================================

ALTER TABLE citas ADD COLUMN IF NOT EXISTS recordatorio_enviado_en TIMESTAMP;

-- Verificación
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'citas' AND column_name = 'recordatorio_enviado_en';
