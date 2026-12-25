"""Reporte PDF de un día. No usa Streamlit: recibe la conexión y la fecha."""
from datetime import date

import psycopg
from fpdf import FPDF

MERCADOS = {"GMML": "Gran Mercado Mayorista de Lima (GMML)",
            "MMF2": "Mercado Mayorista de Frutas N° 2 (MMF)"}


def consultar(cur, sql, parametros):
    cur.execute(sql, parametros)
    return cur.fetchall()


def numero(valor, decimales=2):
    return "-" if valor is None else f"{valor:,.{decimales}f}"


class Reporte(FPDF):
    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.cell(0, 8, f"Fuente: MIDAGRI. Página {self.page_no()} de {{nb}}", align="C")

    def titulo(self, texto, tamano=12):
        if self.will_page_break(30):  # evita un título suelto al pie de la página
            self.add_page()
        self.ln(3)
        self.set_font("Helvetica", "B", tamano)
        self.cell(0, 8, texto, new_x="LMARGIN", new_y="NEXT")

    def nota(self, texto):
        self.set_font("Helvetica", size=9)
        self.multi_cell(0, 5, texto, new_x="LMARGIN", new_y="NEXT")

    def cuadro(self, encabezados, filas, anchos):
        self.set_font("Helvetica", size=8)
        alineado = ["LEFT"] + ["RIGHT"] * (len(encabezados) - 1)
        with self.table(col_widths=anchos, text_align=alineado, line_height=4.5) as tabla:
            tabla.row(encabezados)
            for fila in filas:
                tabla.row(fila)


def generar(url, fecha: date) -> bytes:
    pdf = Reporte()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Precios mayoristas de Lima", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=11)
    pdf.cell(0, 6, f"Reporte del {fecha:%d/%m/%Y}", new_x="LMARGIN", new_y="NEXT")

    with psycopg.connect(url) as conexion, conexion.cursor() as cur:
        variacion = consultar(cur,
            "SELECT mercado, producto, precio_kg_anterior, precio_kg_actual, variacion_pct "
            "FROM dw.fn_variacion_semanal(%s) ORDER BY variacion_pct", (fecha,))

        for codigo, nombre in MERCADOS.items():
            filas = consultar(cur,
                "SELECT producto, ingreso_t, precio_kg, origen FROM dw.v_diario "
                "WHERE fecha = %s AND mercado = %s ORDER BY producto", (fecha, codigo))
            if codigo != next(iter(MERCADOS)):
                pdf.add_page()  # cada mercado empieza en hoja nueva
            pdf.titulo(nombre, 13)
            if not filas:
                pdf.nota("Sin datos para este día.")
                continue

            total = sum(f[1] for f in filas if f[1] is not None)
            pdf.nota(f"Ingreso del día: {total:,.0f} toneladas. Productos: {len(filas)}.")
            if any(f[3] == "recuperado" for f in filas):
                pdf.nota("Datos recuperados de la columna 'Ayer' de un reporte posterior.")

            propios = [v for v in variacion if v[0] == codigo]
            bloques = (
                ("Mayores subidas", [v for v in reversed(propios) if v[4] > 0][:10]),
                ("Mayores bajadas", [v for v in propios if v[4] < 0][:10]))
            for titulo, lista in bloques:
                pdf.titulo(f"{titulo} (7 días frente a los 7 anteriores)", 11)
                if lista:
                    pdf.cuadro(
                        ("Producto", "S/ por kg antes", "S/ por kg ahora", "Variación %"),
                        [(v[1], numero(v[2]), numero(v[3]), numero(v[4], 1)) for v in lista],
                        (46, 18, 18, 18))
                else:
                    pdf.nota("No hay datos suficientes para comparar.")

            pdf.titulo("Precios e ingreso del día", 11)
            pdf.cuadro(("Producto", "Ingreso (t)", "S/ por kg"),
                       [(f[0], numero(f[1], 0), numero(f[2])) for f in filas],
                       (60, 20, 20))

    return bytes(pdf.output())