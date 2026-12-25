-- Usuario de solo lectura para el dashboard.
-- Cambia la contraseña SOLO en el editor de Neon; nunca la guardes en este archivo.
CREATE ROLE lector LOGIN PASSWORD 'CAMBIA_ESTA_CLAVE';

GRANT USAGE ON SCHEMA dw TO lector;
GRANT SELECT ON ALL TABLES IN SCHEMA dw TO lector;   -- tablas y vistas
ALTER DEFAULT PRIVILEGES IN SCHEMA dw GRANT SELECT ON TABLES TO lector;