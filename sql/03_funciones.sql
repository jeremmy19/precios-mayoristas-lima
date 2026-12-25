-- Funciones para el dashboard: los mismos cálculos de las vistas, con fechas.
-- Se puede ejecutar varias veces.

-- 1. Variación: 7 días hasta el último dato de cada mercado (<= p_hasta) vs los 7 anteriores
CREATE OR REPLACE FUNCTION dw.fn_variacion_semanal(p_hasta date)
RETURNS TABLE (mercado text, categoria text, producto text,
               precio_kg_anterior numeric, precio_kg_actual numeric, variacion_pct numeric)
LANGUAGE sql STABLE AS $$
    WITH corte AS (
        SELECT d.mercado, max(d.fecha) AS hasta
        FROM dw.v_diario d
        WHERE d.fecha <= p_hasta
        GROUP BY d.mercado
    ),
    semanas AS (
        SELECT d.mercado, d.categoria, d.producto,
               avg(d.precio_kg) FILTER (WHERE d.fecha > c.hasta - 7)  AS actual,
               avg(d.precio_kg) FILTER (WHERE d.fecha <= c.hasta - 7) AS anterior,
               count(*) FILTER (WHERE d.fecha > c.hasta - 7)          AS dias_actual,
               count(*) FILTER (WHERE d.fecha <= c.hasta - 7)         AS dias_anterior
        FROM dw.v_precio_propio d
        JOIN corte c ON c.mercado = d.mercado
        WHERE d.fecha > c.hasta - 14 AND d.fecha <= c.hasta
        GROUP BY d.mercado, d.categoria, d.producto
    )
    SELECT s.mercado, s.categoria, s.producto,
           round(s.anterior, 2), round(s.actual, 2),
           round(100 * (s.actual - s.anterior) / s.anterior, 1)
    FROM semanas s
    WHERE s.dias_actual >= 3 AND s.dias_anterior >= 3
$$;

-- 3 y 4. Inestabilidad y relación volumen-precio dentro de un rango de fechas
CREATE OR REPLACE FUNCTION dw.fn_estadistica_producto(p_desde date, p_hasta date)
RETURNS TABLE (mercado text, categoria text, producto text, dias bigint,
               precio_kg_promedio numeric, coef_variacion_pct numeric, correlacion numeric)
LANGUAGE sql STABLE AS $$
    SELECT d.mercado, d.categoria, d.producto, count(*),
           round(avg(d.precio_kg), 2),
           round(100 * stddev_samp(d.precio_kg) / avg(d.precio_kg), 1),
           round(corr(d.precio_kg, d.ingreso_t)::numeric, 2)
    FROM dw.v_precio_propio d
    WHERE d.fecha BETWEEN p_desde AND p_hasta
    GROUP BY d.mercado, d.categoria, d.producto
    HAVING count(*) >= 10   -- con menos días el resultado no dice mucho
$$;