"""Carga data/processed/filas.csv en la base: staging y luego el modelo estrella.

Uso:  python src/carga.py
Se puede repetir: no duplica filas. Todo va en una transacción (o entra todo o nada).
"""
import csv
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from rangos import revisar

RAIZ = Path(__file__).resolve().parent.parent
FILAS = RAIZ / "data" / "processed" / "filas.csv"
PRODUCTOS = RAIZ / "config" / "productos.csv"

COLUMNAS = ("fecha, mercado, producto, ingreso_t, unidad, "
            "equiv_kg, precio, origen, archivo")

SQL_FECHAS = """
INSERT INTO dw.dim_fecha (fecha_id, fecha, dia_semana, semana_iso, anio_iso, mes, anio)
SELECT DISTINCT to_char(fecha, 'YYYYMMDD')::int, fecha,
       extract(isodow FROM fecha), extract(week FROM fecha),
       extract(isoyear FROM fecha), extract(month FROM fecha), extract(year FROM fecha)
FROM staging.reporte_fila
ON CONFLICT (fecha_id) DO NOTHING
"""

# Un dato recuperado nunca pisa a uno oficial o manual; las filas iguales no se tocan
SQL_HECHOS = """
INSERT INTO dw.hecho_abastecimiento AS h
       (fecha_id, mercado_id, producto_id, ingreso_t, unidad, equiv_kg,
        precio_unidad, origen)
SELECT to_char(s.fecha, 'YYYYMMDD')::int, m.mercado_id, p.producto_id,
       nullif(s.ingreso_t, '')::numeric, s.unidad,
       nullif(s.equiv_kg, '')::numeric, nullif(s.precio, '')::numeric, s.origen
FROM staging.reporte_fila s
JOIN dw.dim_mercado m ON m.codigo = s.mercado
JOIN dw.dim_producto p ON p.nombre = s.producto
ON CONFLICT (fecha_id, mercado_id, producto_id) DO UPDATE
SET ingreso_t = excluded.ingreso_t,
    unidad = excluded.unidad,
    equiv_kg = excluded.equiv_kg,
    precio_unidad = excluded.precio_unidad,
    origen = excluded.origen,
    actualizado_en = now()
WHERE (excluded.origen <> 'recuperado' OR h.origen = 'recuperado')
  AND (h.ingreso_t, h.unidad, h.equiv_kg, h.precio_unidad, h.origen)
      IS DISTINCT FROM
      (excluded.ingreso_t, excluded.unidad, excluded.equiv_kg,
       excluded.precio_unidad, excluded.origen)
"""

# Fechas cuyo reporte (oficial o manual) aún no estaba en la base; se consulta ANTES de cargar
SQL_NUEVOS = """
SELECT DISTINCT s.mercado, s.fecha
FROM staging.reporte_fila s
WHERE s.origen <> 'recuperado'
  AND NOT EXISTS (SELECT 1 FROM dw.v_diario v
                  WHERE v.fecha = s.fecha AND v.mercado = s.mercado AND v.origen = s.origen)
ORDER BY s.mercado, s.fecha
"""


def registrar(cur, tipo, nuevos, cambiadas, avisos):
    """Anota la carga en el historial que muestra el dashboard."""
    cur.execute(
        "INSERT INTO dw.registro_carga (tipo, fechas_gmml, fechas_mmf, filas_cambiadas, avisos) "
        "VALUES (%s, %s, %s, %s, %s)",
        (tipo, [f for m, f in nuevos if m == "GMML"],
         [f for m, f in nuevos if m == "MMF2"], cambiadas, avisos))


def leer_csv(ruta):
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    load_dotenv(RAIZ / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Falta DATABASE_URL en el archivo .env")
    if not FILAS.exists():
        sys.exit("No existe filas.csv: ejecuta antes src/extraccion.py")

    filas = leer_csv(FILAS)
    productos = leer_csv(PRODUCTOS)

    with psycopg.connect(url) as conexion, conexion.cursor() as cur:
        print("1) Productos")
        cur.executemany(
            "INSERT INTO dw.dim_producto (nombre, categoria) VALUES (%s, %s) "
            "ON CONFLICT (nombre) DO UPDATE SET categoria = excluded.categoria",
            [(p["nombre"], p["categoria"]) for p in productos])

        print(f"2) Staging: {len(filas)} filas")
        cur.execute("TRUNCATE staging.reporte_fila")  # solo guarda la última carga
        with cur.copy(f"COPY staging.reporte_fila ({COLUMNAS}) FROM STDIN") as copia:
            nombres = [c.strip() for c in COLUMNAS.split(",")]
            for fila in filas:
                copia.write_row([fila[c] for c in nombres])

        print("3) Rangos")
        avisos = revisar(cur)  # con un valor imposible se detiene aquí
        for aviso in avisos:
            print("   AVISO:", aviso)

        print("4) Fechas y tabla de hechos")
        cur.execute(SQL_FECHAS)
        cur.execute(SQL_NUEVOS)
        nuevos = cur.fetchall()
        cur.execute(SQL_HECHOS)
        cambiadas = cur.rowcount

        # Ninguna fila de staging puede quedarse fuera
        cur.execute("""
            SELECT count(*) FROM staging.reporte_fila s
            WHERE NOT EXISTS (
                SELECT 1 FROM dw.v_diario v
                WHERE v.fecha = s.fecha AND v.mercado = s.mercado
                  AND v.producto = s.producto)""")
        sin_cargar = cur.fetchone()[0]
        if sin_cargar:
            raise RuntimeError(f"{sin_cargar} filas no llegaron al modelo; no se guarda nada")

        cur.execute("SELECT count(*) FROM dw.hecho_abastecimiento")
        total = cur.fetchone()[0]

        # GitHub Actions define GITHUB_EVENT_NAME; en tu PC no existe
        evento = os.environ.get("GITHUB_EVENT_NAME")
        tipo = {"schedule": "Automática", "workflow_dispatch": "Ejecutada a mano en GitHub",
                None: "Desde la PC"}.get(evento, evento)
        registrar(cur, tipo, nuevos, cambiadas, avisos)

    print(f"OK: {cambiadas} filas nuevas o actualizadas | total en la tabla: {total}")


if __name__ == "__main__":
    main()