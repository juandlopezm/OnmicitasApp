-- =============================================================================
-- OmniCitas — Correo de contacto del afiliado (notificaciones)
--
-- user-service agrega esta columna solo al arrancar (init_db); este script es
-- para aplicarla a mano. Es idempotente: se puede ejecutar más de una vez.
--
-- DATABASE: omnicitas_users  (user-service)
-- =============================================================================

ALTER TABLE afiliados ADD COLUMN IF NOT EXISTS correo VARCHAR(120);

-- Verificación
SELECT column_name, data_type, character_maximum_length
FROM information_schema.columns
WHERE table_name = 'afiliados' AND column_name = 'correo';
