-- Esquema inicial: staging + modelo estrella (PostgreSQL)
-- Granularidad de la tabla de hechos: una fila por producto y por día.

CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;

-- Datos crudos tal como salen del PDF
CREATE TABLE IF NOT EXISTS staging.reporte_fila (
    fila_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fecha        date NOT NULL,
    producto     text NOT NULL,
    ingreso_t    text,
    unidad       text,
    equiv_kg     text,
    precio       text,
    origen       text NOT NULL CHECK (origen IN ('oficial', 'recuperado', 'manual')),
    archivo      text,                   -- PDF de procedencia (vacío si es manual)
    cargado_en   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS dw.dim_producto (
    producto_id  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre       text NOT NULL UNIQUE,   -- sin las notas "1/" o "2/"
    categoria    text NOT NULL CHECK (categoria IN
                 ('Frutas', 'Hortalizas', 'Legumbres', 'Tubérculos y raíces'))
);

CREATE TABLE IF NOT EXISTS dw.dim_fecha (
    fecha_id     integer PRIMARY KEY,    -- formato AAAAMMDD
    fecha        date NOT NULL UNIQUE,
    dia_semana   smallint NOT NULL CHECK (dia_semana BETWEEN 1 AND 7),
    semana_iso   smallint NOT NULL CHECK (semana_iso BETWEEN 1 AND 53),
    anio_iso     smallint NOT NULL,      -- año al que pertenece la semana ISO
    mes          smallint NOT NULL CHECK (mes BETWEEN 1 AND 12),
    anio         smallint NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.hecho_abastecimiento (
    fecha_id      integer NOT NULL REFERENCES dw.dim_fecha,
    producto_id   integer NOT NULL REFERENCES dw.dim_producto,
    ingreso_t     numeric(10,2) CHECK (ingreso_t >= 0),     -- NULL = sin dato (":")
    unidad        text,
    equiv_kg      numeric(8,2)  CHECK (equiv_kg > 0),
    precio_unidad numeric(10,2) CHECK (precio_unidad > 0),  -- S/ por unidad de medida
    origen        text NOT NULL CHECK (origen IN ('oficial', 'recuperado', 'manual')),
    actualizado_en timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (fecha_id, producto_id)
);

CREATE INDEX IF NOT EXISTS ix_hecho_producto
    ON dw.hecho_abastecimiento (producto_id, fecha_id);

CREATE OR REPLACE VIEW dw.v_diario AS
SELECT f.fecha,
       p.nombre AS producto,
       p.categoria,
       h.ingreso_t,
       h.unidad,
       h.equiv_kg,
       h.precio_unidad,
       round(h.precio_unidad / h.equiv_kg, 4) AS precio_kg,
       h.origen
FROM dw.hecho_abastecimiento h
JOIN dw.dim_fecha f USING (fecha_id)
JOIN dw.dim_producto p USING (producto_id);
