"""Validación de rangos contra una base PostgreSQL de prueba (nunca la de Neon).

Se ejecuta en GitHub Actions; en una PC sin TEST_DATABASE_URL se omite.
"""
import os
from datetime import date

import psycopg
import pytest

from carga import COLUMNAS, SQL_FECHAS, SQL_HECHOS
from conftest import RAIZ
from rangos import revisar

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="no hay base de prueba")


def poner_en_staging(cur, filas):
    """filas: lista de (fecha, precio). Todas son de Acelga, atado de 1 kg."""
    cur.execute("TRUNCATE staging.reporte_fila")
    for fecha, precio in filas:
        cur.execute(
            f"INSERT INTO staging.reporte_fila ({COLUMNAS}) VALUES "
            "(%s, 'GMML', 'Acelga', '10', 'Atado', '1', %s, 'oficial', 'prueba')",
            (fecha, str(precio)))


@pytest.fixture
def cur():
    """Base con 10 días a S/ 5.00. Al terminar se deshace todo."""
    with psycopg.connect(URL) as conexion, conexion.cursor() as cursor:
        cursor.execute((RAIZ / "sql" / "01_esquema.sql").read_text(encoding="utf-8"))
        cursor.execute("INSERT INTO dw.dim_producto (nombre, categoria) "
                       "VALUES ('Acelga', 'Hortalizas') ON CONFLICT DO NOTHING")
        poner_en_staging(cursor, [(date(2026, 1, d), 5) for d in range(1, 11)])
        cursor.execute(SQL_FECHAS)
        cursor.execute(SQL_HECHOS)
        yield cursor
        conexion.rollback()


def test_un_precio_normal_no_avisa(cur):
    poner_en_staging(cur, [(date(2026, 1, 11), 5.5)])
    assert revisar(cur) == []


def test_un_precio_inusual_avisa(cur):
    poner_en_staging(cur, [(date(2026, 1, 11), 15)])  # 3 veces lo habitual
    assert len(revisar(cur)) == 1


def test_un_error_de_escritura_detiene_la_carga(cur):
    poner_en_staging(cur, [(date(2026, 1, 11), 75)])  # 15 veces lo habitual
    with pytest.raises(ValueError, match="fuera de rango"):
        revisar(cur)