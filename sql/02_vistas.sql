-- Vistas para las 5 preguntas del dashboard. Se puede ejecutar varias veces.
-- La pregunta 2 (evolución del precio por kg) usa dw.v_diario, del primer script.

-- Base de los rankings: sin los precios que el GMML copia de otra variedad
CREATE OR REPLACE VIEW dw.v_precio_propio AS
SELECT fecha, mercado, categoria, producto, ingreso_t, precio_kg
FROM dw.v_diario
WHERE precio_kg IS NOT NULL
  AND NOT (mercado = 'GMML'
           AND producto IN ('Papa Yungay', 'Papa Canchan', 'Papa Unica'));

-- 1. ¿Qué subió o bajó más? Últimos 7 días contra los 7 anteriores de cada mercado
CREATE OR REPLACE VIEW dw.v_variacion_semanal AS
WITH corte AS (
    SELECT mercado, max(fecha) AS hasta FROM dw.v_diario GROUP BY mercado
),
semanas AS (
    SELECT d.mercado, d.categoria, d.producto, c.hasta,
           avg(d.precio_kg) FILTER (WHERE d.fecha > c.hasta - 7)  AS actual,
           avg(d.precio_kg) FILTER (WHERE d.fecha <= c.hasta - 7) AS anterior,
           count(*) FILTER (WHERE d.fecha > c.hasta - 7)          AS dias_actual,
           count(*) FILTER (WHERE d.fecha <= c.hasta - 7)         AS dias_anterior
    FROM dw.v_precio_propio d
    JOIN corte c USING (mercado)
    WHERE d.fecha > c.hasta - 14
    GROUP BY d.mercado, d.categoria, d.producto, c.hasta
)
SELECT mercado, categoria, producto, hasta,
       round(anterior, 2) AS precio_kg_anterior,
       round(actual, 2)   AS precio_kg_actual,
       round(100 * (actual - anterior) / anterior, 1) AS variacion_pct
FROM semanas
WHERE dias_actual >= 3 AND dias_anterior >= 3;

-- 3. ¿Cuando ingresa más volumen, baja el precio? (correlación: -1 a 1)
CREATE OR REPLACE VIEW dw.v_volumen_precio AS
SELECT mercado, categoria, producto,
       count(*) AS dias,
       round(corr(precio_kg, ingreso_t)::numeric, 2) AS correlacion
FROM dw.v_precio_propio
WHERE ingreso_t IS NOT NULL
GROUP BY mercado, categoria, producto
HAVING count(*) >= 60;

-- 4. ¿Qué precios son más inestables? Coeficiente de variación
CREATE OR REPLACE VIEW dw.v_inestabilidad AS
SELECT mercado, categoria, producto,
       count(*) AS dias,
       round(avg(precio_kg), 2) AS precio_kg_promedio,
       round(100 * stddev_samp(precio_kg) / avg(precio_kg), 1) AS coef_variacion_pct
FROM dw.v_precio_propio
GROUP BY mercado, categoria, producto
HAVING count(*) >= 60;

-- 5. ¿Cuánto ingresa y qué productos pesan más? Por mes
CREATE OR REPLACE VIEW dw.v_volumen_mensual AS
SELECT date_trunc('month', fecha)::date AS mes, mercado, categoria, producto,
       sum(ingreso_t) AS toneladas,
       round(100 * sum(ingreso_t)
             / nullif(sum(sum(ingreso_t)) OVER (
                   PARTITION BY date_trunc('month', fecha), mercado), 0), 2)
           AS participacion_pct
FROM dw.v_diario
GROUP BY date_trunc('month', fecha), mercado, categoria, producto;