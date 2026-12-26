"""Carga de un reporte PDF desde el dashboard, con las mismas validaciones del proceso diario."""
import io
import sys
from datetime import date, timedelta
from pathlib import Path

import psycopg

RAIZ = Path(__file__).resolve().parent.parent
sys.path.append(str(RAIZ / "src"))

from carga import (COLUMNAS, SQL_FECHAS, SQL_HECHOS, SQL_NUEVOS, leer_csv,  # noqa: E402
                   registrar)
from extraccion import leer_pdf, valores  # noqa: E402
from rangos import revisar  # noqa: E402


class ReporteRechazado(Exception):
    pass


def cargar_pdf(url, contenido: bytes, mercado: str, fecha: date) -> str:
    """Valida el PDF y lo carga como 'manual'. Si algo falla, no se guarda nada."""
    productos = {p["nombre"] for p in leer_csv(RAIZ / "config" / "productos.csv")}
    try:
        impresa, filas, errores = leer_pdf(io.BytesIO(contenido), productos)
    except Exception as error:
        raise ReporteRechazado(f"No se pudo leer el PDF: {error}") from error
    if not filas:
        raise ReporteRechazado(
            "El PDF no tiene la tabla del reporte diario (10 columnas). "
            "Comprueba que sea el reporte de ingreso y precios del GMML o del MMF.")
    if impresa is None:
        raise ReporteRechazado("No se encontró la fecha impresa en el PDF.")
    if impresa != fecha:
        raise ReporteRechazado(f"La fecha impresa en el PDF es {impresa:%d/%m/%Y}, "
                               f"no {fecha:%d/%m/%Y}.")
    if errores:
        raise ReporteRechazado("; ".join(errores[:10]))

    archivo = f"manual/{mercado}_{fecha}.pdf"
    nuevas = []
    try:
        for nombre, fila in filas.items():
            for dia, origen, col_ingreso, col_precio in (
                    (fecha, "manual", 2, 8),
                    (fecha - timedelta(days=1), "recuperado", 1, 7)):
                v = valores(fila, col_ingreso, col_precio, archivo, nombre)
                nuevas.append({"fecha": dia, "mercado": mercado, "producto": nombre,
                               "origen": origen, **v})
    except ValueError as error:
        raise ReporteRechazado(str(error)) from error

    with psycopg.connect(url) as conexion, conexion.cursor() as cur:
        # ¿El PDF es del mercado elegido? Sus productos deben ser los habituales de ese mercado
        cur.execute("SELECT DISTINCT producto FROM dw.v_diario WHERE mercado = %s", (mercado,))
        habituales = {f[0] for f in cur.fetchall()}
        if habituales and len(filas.keys() & habituales) < 0.8 * len(filas):
            raise ReporteRechazado("Los productos no corresponden al mercado elegido.")

        cur.execute("SELECT 1 FROM dw.v_diario WHERE fecha = %s AND mercado = %s "
                    "AND origen = 'oficial' LIMIT 1", (fecha, mercado))
        if cur.fetchone():
            raise ReporteRechazado("Ya hay datos oficiales para ese mercado y fecha.")

        cur.execute("TRUNCATE staging.reporte_fila")
        nombres = [c.strip() for c in COLUMNAS.split(",")]
        with cur.copy(f"COPY staging.reporte_fila ({COLUMNAS}) FROM STDIN") as copia:
            for fila in nuevas:
                copia.write_row([fila[c] for c in nombres])
        try:
            avisos = revisar(cur)
        except ValueError as error:
            raise ReporteRechazado(str(error)) from error
        cur.execute(SQL_FECHAS)
        cur.execute(SQL_NUEVOS)
        nuevos = cur.fetchall()
        cur.execute(SQL_HECHOS)
        cambiadas = cur.rowcount
        registrar(cur, "Carga manual", nuevos, cambiadas, avisos)

    mensaje = f"Carga correcta: {len(filas)} productos, {cambiadas} filas nuevas o actualizadas."
    if avisos:
        mensaje += (f" Hay {len(avisos)} valores inusuales: revísalos en la página "
                    "Actualizaciones.")
    return mensaje