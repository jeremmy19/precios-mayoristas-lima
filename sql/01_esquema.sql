-- Esquema inicial: staging + modelo estrella (PostgreSQL)
-- Grano de la tabla de hechos: una fila por mercado, producto y día.

CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;

-- Filas ya limpias por extraccion.py, todavía como texto (los originales son los PDF)
CREATE TABLE IF NOT EXISTS staging.reporte_fila (
    fila_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fecha        date NOT NULL,          -- día al que corresponden los valores
    mercado      text NOT NULL,          -- código: GMML o MMF2
    producto     text NOT NULL,
    ingreso_t    text,
    unidad       text,
    equiv_kg     text,
    precio       text,
    origen       text NOT NULL CHECK (origen IN ('oficial', 'recuperado', 'manual')),
    archivo      text,                   -- PDF de procedencia (vacío si es manual)
    cargado_en   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS dw.dim_mercado (
    mercado_id   smallint PRIMARY KEY,
    codigo       text NOT NULL UNIQUE,
    nombre       text NOT NULL
);

INSERT INTO dw.dim_mercado (mercado_id, codigo, nombre) VALUES
    (1, 'GMML', 'Gran Mercado Mayorista de Lima'),
    (2, 'MMF2', 'Mercado Mayorista de Frutas N° 2')
ON CONFLICT (mercado_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS dw.dim_producto (
    producto_id  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre       text NOT NULL UNIQUE,   -- sin las notas "1/" o "2/"
    categoria    text NOT NULL CHECK (categoria IN
                 ('Frutas', 'Hortalizas', 'Legumbres', 'Tubérculos y raíces'))
);

CREATE TABLE IF NOT EXISTS dw.dim_fecha (
    fecha_id     integer PRIMARY KEY,    -- formato AAAAMMDD
    fecha        date NOT NULL UNIQUE,
    dia_semana   smallint NOT NULL CHECK (dia_semana BETWEEN 1 AND 7),  -- 1 = lunes
    semana_iso   smallint NOT NULL CHECK (semana_iso BETWEEN 1 AND 53),
    anio_iso     smallint NOT NULL,      -- año al que pertenece la semana ISO
    mes          smallint NOT NULL CHECK (mes BETWEEN 1 AND 12),
    anio         smallint NOT NULL
);

CREATE TABLE IF NOT EXISTS dw.hecho_abastecimiento (
    fecha_id      integer NOT NULL REFERENCES dw.dim_fecha,
    mercado_id    smallint NOT NULL REFERENCES dw.dim_mercado,
    producto_id   integer NOT NULL REFERENCES dw.dim_producto,
    ingreso_t     numeric(10,2) CHECK (ingreso_t >= 0),     -- NULL = sin dato (":")
    unidad        text,
    equiv_kg      numeric(8,2)  CHECK (equiv_kg > 0),
    precio_unidad numeric(10,2) CHECK (precio_unidad > 0),  -- S/ por unidad de medida
    origen        text NOT NULL CHECK (origen IN ('oficial', 'recuperado', 'manual')),
    actualizado_en timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (fecha_id, mercado_id, producto_id)  -- impide duplicar al repetir la carga
);

CREATE INDEX IF NOT EXISTS ix_hecho_producto
    ON dw.hecho_abastecimiento (producto_id, mercado_id, fecha_id);

CREATE OR REPLACE VIEW dw.v_diario AS
SELECT f.fecha,
       m.codigo AS mercado,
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
JOIN dw.dim_producto p USING (producto_id)
JOIN dw.dim_mercado m USING (mercado_id);