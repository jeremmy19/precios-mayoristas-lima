-- Historial de actualizaciones: una fila por cada carga. Se puede ejecutar varias veces.
CREATE TABLE IF NOT EXISTS dw.registro_carga (
    registro_id     int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ejecutado_en    timestamptz NOT NULL DEFAULT now(),
    tipo            text        NOT NULL,
    fechas_gmml     date[]      NOT NULL,  -- reportes nuevos del GMML (vacío = ninguno)
    fechas_mmf      date[]      NOT NULL,  -- reportes nuevos del MMF
    filas_cambiadas int         NOT NULL,
    avisos          text[]      NOT NULL DEFAULT '{}'  -- valores inusuales por revisar
);

GRANT SELECT ON dw.registro_carga TO lector, cargador;
GRANT INSERT ON dw.registro_carga TO cargador;