-- Usuario para la carga manual: puede agregar y actualizar datos, no borrarlos.
-- Cambia la contraseña SOLO en el editor de Neon; nunca la guardes en este archivo.
CREATE ROLE cargador LOGIN PASSWORD 'CONTRA_CARGA';

GRANT USAGE ON SCHEMA staging, dw TO cargador;
GRANT SELECT, INSERT, TRUNCATE ON staging.reporte_fila TO cargador;  -- área temporal
GRANT SELECT ON ALL TABLES IN SCHEMA dw TO cargador;
GRANT INSERT ON dw.dim_fecha TO cargador;
GRANT INSERT, UPDATE ON dw.hecho_abastecimiento TO cargador;