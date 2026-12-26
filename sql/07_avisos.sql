-- Guarda en el historial los avisos de valores inusuales. Se puede ejecutar varias veces.
ALTER TABLE dw.registro_carga ADD COLUMN IF NOT EXISTS avisos text[] NOT NULL DEFAULT '{}';