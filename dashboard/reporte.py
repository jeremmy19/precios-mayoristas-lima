"""Reporte PDF de un día. No usa Streamlit: recibe la conexión y la fecha."""
from datetime import date

import psycopg
from fpdf import FPDF

MERCADOS = {"GMML": "Gran Mercado Mayorista de Lima",
            "MMF2": "Mercado Mayorista de Frutas N° 2"}

TINTA, GRIS, LINEA, FONDO = (33, 37, 41), (110, 117, 125), (218, 221, 225), (245, 246, 247)
ROJO, VERDE = (165, 58, 48), (46, 115, 78)


def consultar(cur, sql, parametros):
    cur.execute(sql, parametros)
    return cur.fetchall()


def numero(valor, decimales=2):
    return "-" if valor is None else f"{valor:,.{decimales}f}"


class Reporte(FPDF):
    def __init__(self, fecha):
        super().__init__()
        self.fecha = fecha
        self.set_margins(16, 14, 16)
        self.set_auto_page_break(True, margin=16)

    def header(self):
        if self.page_no() > 1:
            self.texto(16, 8, 100, "Precios mayoristas de Lima", 8, GRIS)
            self.texto(94, 8, 100, f"{self.fecha:%d/%m/%Y}", 8, GRIS, alinear="R")
            self.set_y(18)

    def footer(self):
        self.set_draw_color(*LINEA)
        self.line(16, self.h - 13, self.w - 16, self.h - 13)
        self.texto(16, self.h - 12, 100, "Fuente: MIDAGRI. Precios mayoristas en soles.", 7.5, GRIS)
        self.texto(94, self.h - 12, 100, f"Página {self.page_no()} de {{nb}}", 7.5, GRIS,
                   alinear="R")

    def texto(self, x, y, ancho, texto, tamano=9, color=TINTA, estilo="", alinear="L", alto=5):
        self.set_xy(x, y)
        self.set_font("Helvetica", estilo, tamano)
        self.set_text_color(*color)
        self.cell(ancho, alto, texto, align=alinear)

    def regla(self, y, color=LINEA, grosor=0.2, x=16, ancho=178):
        self.set_draw_color(*color)
        self.set_line_width(grosor)
        self.line(x, y, x + ancho, y)
        self.set_line_width(0.2)

    def nombre_mercado(self, nombre, y):
        self.texto(16, y, 178, nombre, 13, TINTA, "B", alto=7)
        self.regla(y + 9, TINTA, 0.4)
        return y + 12

    def cifras(self, y, datos):
        ancho = 178 / len(datos)
        self.set_fill_color(*FONDO)
        self.rect(16, y, 178, 17, style="F")
        for i, (etiqueta, valor) in enumerate(datos):
            x = 16 + i * ancho
            self.texto(x + 4, y + 2, ancho - 4, etiqueta, 8, GRIS)
            self.texto(x + 4, y + 8, ancho - 4, valor, 15, TINTA, "B", alto=7)
        return y + 23

    def ranking(self, y, titulo, filas, color, maximo):
        """Tabla de variaciones con una barra proporcional al cambio."""
        self.texto(16, y, 70, titulo, 10, TINTA, "B")
        for x, ancho, nombre in ((86, 20, "Antes"), (108, 20, "Ahora"), (132, 20, "Cambio")):
            self.texto(x, y, ancho, nombre, 7.5, GRIS, alinear="R")
        y += 6
        self.regla(y)
        if not filas:
            self.texto(16, y + 1, 178, "No hay datos suficientes para comparar.", 9, GRIS)
            return y + 10
        for producto, antes, ahora, cambio in filas:
            self.texto(16, y, 70, producto, 8.5, alto=5.4)
            self.texto(86, y, 20, numero(antes), 8.5, GRIS, alinear="R", alto=5.4)
            self.texto(108, y, 20, numero(ahora), 8.5, alinear="R", alto=5.4)
            self.texto(132, y, 20, f"{cambio:+.1f}%", 8.5, color, "B", "R", alto=5.4)
            self.set_fill_color(*color)
            self.rect(158, y + 1.7, max(36 * float(abs(cambio)) / maximo, 0.6), 2, style="F")
            y += 5.4
            self.regla(y)
        return y + 6

    def lista(self, filas, y):
        """Todos los productos, en dos columnas."""
        mitad = (len(filas) + 1) // 2
        alto = min(5.6, (self.h - 22 - y - 6) / max(mitad, 1))
        for columna, grupo in enumerate((filas[:mitad], filas[mitad:])):
            x = 16 + columna * 92
            self.texto(x, y, 50, "Producto", 7.5, GRIS)
            self.texto(x + 50, y, 18, "Ingreso (t)", 7.5, GRIS, alinear="R")
            self.texto(x + 68, y, 18, "S/ por kg", 7.5, GRIS, alinear="R")
            self.regla(y + 5.5, x=x, ancho=86)
            fila_y = y + 6
            for i, (producto, ingreso, precio, _) in enumerate(grupo):
                if i % 2:
                    self.set_fill_color(*FONDO)
                    self.rect(x, fila_y, 86, alto, style="F")
                self.texto(x, fila_y, 50, producto, 7.8, alto=alto)
                self.texto(x + 50, fila_y, 18, numero(ingreso, 0), 7.8, GRIS, alinear="R", alto=alto)
                self.texto(x + 68, fila_y, 18, numero(precio), 7.8, alinear="R", alto=alto)
                fila_y += alto


def generar(url, fecha: date) -> bytes:
    pdf = Reporte(fecha)
    with psycopg.connect(url) as conexion, conexion.cursor() as cur:
        variacion = consultar(cur,
            "SELECT mercado, producto, precio_kg_anterior, precio_kg_actual, variacion_pct "
            "FROM dw.fn_variacion_semanal(%s) ORDER BY variacion_pct", (fecha,))

        for codigo, nombre in MERCADOS.items():
            filas = consultar(cur,
                "SELECT producto, ingreso_t, precio_kg, origen FROM dw.v_diario "
                "WHERE fecha = %s AND mercado = %s ORDER BY producto", (fecha, codigo))
            pdf.add_page()
            y = 18
            if pdf.page_no() == 1:
                pdf.texto(16, 14, 130, "Precios mayoristas de Lima", 19, TINTA, "B", alto=9)
                pdf.texto(16, 23, 130, f"Reporte del día {fecha:%d/%m/%Y}", 10, GRIS)
                y = 34
            y = pdf.nombre_mercado(nombre, y)
            if not filas:
                pdf.texto(16, y, 178, "Sin datos para este día.", 10, GRIS)
                continue

            propios = [v[1:] for v in variacion if v[0] == codigo]
            suben = [v for v in reversed(propios) if v[3] > 0]
            bajan = [v for v in propios if v[3] < 0]
            total = sum(f[1] for f in filas if f[1] is not None)
            y = pdf.cifras(y, (("Ingreso del día", f"{total:,.0f} t"),
                               ("Productos", str(len(filas))),
                               ("Subieron en la semana", str(len(suben))),
                               ("Bajaron en la semana", str(len(bajan)))))
            if any(f[3] == "recuperado" for f in filas):
                pdf.texto(16, y - 4, 178, "Datos recuperados de la columna 'Ayer' de un reporte "
                          "posterior.", 8, GRIS)
                y += 3

            maximo = max((float(abs(v[3])) for v in suben[:10] + bajan[:10]), default=1)
            y = pdf.ranking(y, "Mayores subidas", suben[:10], ROJO, maximo)
            y = pdf.ranking(y, "Mayores bajadas", bajan[:10], VERDE, maximo)
            pdf.texto(16, y - 3, 178, "Precio por kg: promedio de los últimos 7 días frente a los "
                      "7 anteriores.", 7.5, GRIS)

            pdf.add_page()
            y = pdf.nombre_mercado(nombre, 18)
            pdf.texto(16, y, 178, "Precios e ingreso del día", 10, TINTA, "B")
            pdf.lista(filas, y + 7)

    return bytes(pdf.output())