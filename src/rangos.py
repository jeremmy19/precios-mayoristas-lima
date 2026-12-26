"""Valida que los datos nuevos tengan valores razonables.

Los límites no son precios fijos: cada dato se compara con la mediana de los últimos datos del
mismo producto y mercado, así que la referencia sube o baja con el tiempo.
Las reglas están en config/rangos.csv.
"""
import csv
from pathlib import Path

RANGOS = Path(__file__).resolve().parent.parent / "config" / "rangos.csv"

# Historia para comparar: lo que llega ahora más lo que ya estaba en la base
SQL_HISTORIA = """
CREATE TEMP TABLE historia ON COMMIT DROP AS
SELECT mercado, producto, fecha,
       nullif(precio, '')::numeric / nullif(nullif(equiv_kg, '')::numeric, 0) AS precio_kg,
       nullif(ingreso_t, '')::numeric AS ingreso_t
FROM staging.reporte_fila
UNION ALL
SELECT v.mercado, v.producto, v.fecha, v.precio_kg, v.ingreso_t
FROM dw.v_diario v
WHERE NOT EXISTS (SELECT 1 FROM staging.reporte_fila s
                  WHERE s.fecha = v.fecha AND s.mercado = v.mercado AND s.producto = v.producto)
"""

# Filas de staging que van a cambiar algo, con lo habitual de ese producto
SQL = """
SELECT s.fecha, s.mercado, s.producto, s.ingreso, s.precio, s.equiv, r.precio_kg, r.ingreso_t
FROM (SELECT fecha, mercado, producto, origen,
             nullif(ingreso_t, '')::numeric AS ingreso,
             nullif(precio, '')::numeric AS precio,
             nullif(equiv_kg, '')::numeric AS equiv
      FROM staging.reporte_fila) s
LEFT JOIN LATERAL (
    SELECT CASE WHEN count(u.precio_kg) >= %(minimo)s THEN
               percentile_cont(0.5) WITHIN GROUP (ORDER BY u.precio_kg) END AS precio_kg,
           CASE WHEN count(u.ingreso_t) >= %(minimo)s THEN
               percentile_cont(0.5) WITHIN GROUP (ORDER BY u.ingreso_t) END AS ingreso_t
    FROM (SELECT v.precio_kg, v.ingreso_t FROM historia v
          WHERE v.mercado = s.mercado AND v.producto = s.producto AND v.fecha < s.fecha
          ORDER BY v.fecha DESC LIMIT %(dias)s) u
) r ON true
WHERE NOT EXISTS (          -- lo que ya está igual en la base no se vuelve a revisar
    SELECT 1 FROM dw.v_diario v
    WHERE v.fecha = s.fecha AND v.mercado = s.mercado AND v.producto = s.producto
      AND ((s.origen = 'recuperado' AND v.origen <> 'recuperado')
           OR (v.precio_unidad, v.equiv_kg, v.ingreso_t)
              IS NOT DISTINCT FROM (s.precio, s.equiv, s.ingreso)))
ORDER BY s.fecha, s.mercado, s.producto
"""


def leer_reglas():
    with open(RANGOS, encoding="utf-8-sig", newline="") as f:
        return {fila["regla"]: float(fila["valor"]) for fila in csv.DictReader(f)}


def revisar(cur):
    """Se llama con staging lleno y ANTES de cargar. Devuelve los avisos.

    Si hay un valor imposible lanza ValueError: la transacción se cancela y no se guarda nada.
    """
    reglas = leer_reglas()
    cur.execute(SQL_HISTORIA)
    cur.execute("CREATE INDEX ON historia (mercado, producto, fecha)")
    cur.execute("ANALYZE historia")
    cur.execute(SQL, {"dias": int(reglas["dias_referencia"]),
                      "minimo": int(reglas["minimo_datos"])})
    errores, avisos = [], []
    for fecha, mercado, producto, ingreso, precio, equiv, habitual, ingreso_habitual \
            in cur.fetchall():
        quien = f"{fecha:%d/%m/%Y} {mercado} {producto}"
        if ((precio is not None and precio <= 0) or (equiv is not None and equiv <= 0)
                or (ingreso is not None and ingreso < 0)):
            errores.append(f"{quien}: valor imposible (precio {precio}, kg {equiv}, "
                           f"ingreso {ingreso})")
            continue
        if precio is not None and equiv is not None and habitual:
            precio_kg = float(precio / equiv)
            veces = max(precio_kg / float(habitual), float(habitual) / precio_kg)
            texto = f"{quien}: S/ {precio_kg:.2f} por kg; lo habitual es S/ {habitual:.2f}"
            if veces >= reglas["precio_error"]:
                errores.append(texto)
            elif veces >= reglas["precio_aviso"]:
                avisos.append(texto)
        if (ingreso is not None and ingreso_habitual
                and ingreso > reglas["ingreso_minimo_t"]
                and float(ingreso) >= reglas["ingreso_aviso"] * float(ingreso_habitual)):
            avisos.append(f"{quien}: ingresaron {ingreso:,.0f} t; lo habitual es "
                          f"{ingreso_habitual:,.0f} t")
    if errores:
        raise ValueError(f"{len(errores)} valores fuera de rango, no se guardó nada: "
                         + "; ".join(errores[:10]))
    return avisos