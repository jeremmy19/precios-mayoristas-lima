"""Los PDF conocidos deben dar siempre los mismos valores, y los inválidos se rechazan."""
from datetime import date

import pytest
from fpdf import FPDF

from carga import leer_csv
from carga_manual import ReporteRechazado, cargar_pdf
from conftest import RAIZ
from extraccion import leer_pdf, valores

PRODUCTOS = {p["nombre"] for p in leer_csv(RAIZ / "config" / "productos.csv")}
GMML = RAIZ / "data" / "raw" / "gmml" / "2026-12-22.pdf"
MMF = RAIZ / "data" / "raw" / "mmf" / "2026-12-23.pdf"


def test_reporte_gmml():
    fecha, filas, errores = leer_pdf(GMML, PRODUCTOS)
    assert errores == []
    assert fecha == date(2026, 12, 22)
    assert len(filas) == 72
    acelga = valores(filas["Acelga"], 2, 8, "gmml", "Acelga")
    assert round(float(acelga["precio"]) / float(acelga["equiv_kg"]), 2) == 5.75


def test_reporte_mmf():
    fecha, filas, errores = leer_pdf(MMF, PRODUCTOS)
    assert errores == []
    assert fecha == date(2026, 12, 23)
    assert len(filas) == 107


# Estos rechazos ocurren antes de conectarse
def test_rechaza_un_pdf_que_no_es_reporte():
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "Esto no es un reporte")
    with pytest.raises(ReporteRechazado):
        cargar_pdf("sin-base", bytes(pdf.output()), "GMML", date(2026, 12, 22))


def test_rechaza_una_fecha_que_no_coincide():
    with pytest.raises(ReporteRechazado, match="fecha impresa"):
        cargar_pdf("sin-base", GMML.read_bytes(), "GMML", date(2026, 12, 21))