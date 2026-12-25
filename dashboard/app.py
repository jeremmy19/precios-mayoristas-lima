"""Dashboard de precios mayoristas de Lima.

Uso:  streamlit run dashboard/app.py
"""
import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import altair as alt
import pandas as pd
import psycopg
import streamlit as st
from dotenv import load_dotenv

from reporte import generar

RAIZ = Path(__file__).resolve().parent.parent
MERCADOS = {"Todos": None, "GMML": "GMML", "MMF (frutas)": "MMF2"}
CATEGORIAS = ["Todas", "Frutas", "Hortalizas", "Legumbres", "Tubérculos y raíces"]

st.set_page_config(page_title="Precios mayoristas de Lima", layout="wide")


def cadena_conexion():
    load_dotenv(RAIZ / ".env")
    url = os.environ.get("DASHBOARD_DATABASE_URL")
    if not url:
        try:  # en Streamlit Community Cloud se guarda en "Secrets"
            url = st.secrets["DASHBOARD_DATABASE_URL"]
        except (KeyError, FileNotFoundError):
            st.error("Falta DASHBOARD_DATABASE_URL")
            st.stop()
    return url


@st.cache_data(ttl=3600, show_spinner="Consultando la base...")
def consultar(sql, parametros=()):
    with psycopg.connect(cadena_conexion()) as conexion, conexion.cursor() as cur:
        cur.execute(sql, parametros)
        tabla = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    for columna in tabla.columns:
        if tabla[columna].map(lambda v: isinstance(v, Decimal)).any():
            tabla[columna] = tabla[columna].astype(float)
    return tabla


def filtrar(tabla):
    if mercado:
        tabla = tabla[tabla["mercado"] == mercado]
    if categoria != "Todas":
        tabla = tabla[tabla["categoria"] == categoria]
    return tabla


def etiquetar(tabla):
    """Distingue el mismo producto en mercados distintos."""
    return tabla.assign(etiqueta=tabla["producto"] + " (" + tabla["mercado"] + ")")


def barras(tabla, columna, titulo, color, orden="-x"):
    if tabla.empty:
        st.info("Sin datos para estos filtros.")
        return
    grafico = alt.Chart(tabla).mark_bar(color=color).encode(
        x=alt.X(f"{columna}:Q", title=titulo),
        y=alt.Y("etiqueta:N", sort=orden, title=None, axis=alt.Axis(labelLimit=250)),
        tooltip=["etiqueta", columna])
    st.altair_chart(grafico, width="stretch")


# ---------- Encabezado y filtros comunes ----------
ultimas = consultar("SELECT mercado, min(fecha) AS desde, max(fecha) AS hasta "
                    "FROM dw.v_diario GROUP BY mercado ORDER BY mercado")
primera, ultima = ultimas["desde"].min(), ultimas["hasta"].max()

titulo, lista, boton = st.columns([5, 1.5, 1], vertical_alignment="bottom")
titulo.title("Precios mayoristas de Lima")
fechas = consultar("SELECT DISTINCT fecha FROM dw.v_diario ORDER BY fecha DESC")["fecha"]
dia = lista.selectbox("Fecha del reporte", fechas, format_func=lambda f: f"{f:%d/%m/%Y}")
url = cadena_conexion()
# El PDF se genera recién al hacer clic
boton.download_button("Reporte PDF", data=lambda: generar(url, dia),
                      file_name=f"reporte_{dia}.pdf", mime="application/pdf",
                      on_click="ignore", width="stretch")
c1, c2, c3, c4 = st.columns(4)
mercado = MERCADOS[c1.selectbox("Mercado", list(MERCADOS))]
categoria = c2.selectbox("Categoría", CATEGORIAS)
desde = c3.date_input("Desde", primera, min_value=primera, max_value=ultima,
                      format="DD/MM/YYYY")
hasta = c4.date_input("Hasta", ultima, min_value=primera, max_value=ultima,
                      format="DD/MM/YYYY")
if desde > hasta:
    st.warning("La fecha 'Desde' es posterior a 'Hasta'.")
    st.stop()

st.caption("Último dato: " + " · ".join(
    f"{f.mercado}: {f.hasta:%d/%m/%Y}" for f in ultimas.itertuples())
    + ". Sin información: GMML sábados (y domingos no recuperados), MMF domingos no "
      "recuperados, y algunos feriados o días sin reporte. Fuente: MIDAGRI.")

diario = filtrar(consultar(
    "SELECT fecha, mercado, categoria, producto, ingreso_t, precio_kg "
    "FROM dw.v_diario WHERE fecha BETWEEN %s AND %s ORDER BY fecha", (desde, hasta)))
if diario.empty:
    st.info("No hay datos para estos filtros.")
    st.stop()

estadistica = etiquetar(filtrar(consultar(
    "SELECT * FROM dw.fn_estadistica_producto(%s, %s)", (desde, hasta))))

resumen, precios, abastecimiento = st.tabs(["Resumen", "Precios", "Abastecimiento"])

# ---------- Página 1 ----------
with resumen:
    variacion = etiquetar(filtrar(consultar(
        "SELECT * FROM dw.fn_variacion_semanal(%s)", (hasta,))))
    # Los últimos 7 días se toman aunque 'Desde' sea más reciente
    semana = filtrar(consultar(
        "SELECT mercado, categoria, ingreso_t FROM dw.v_diario "
        "WHERE fecha > %s AND fecha <= %s", (hasta - timedelta(days=7), hasta)))
    subieron = variacion[variacion["variacion_pct"] > 0]
    bajaron = variacion[variacion["variacion_pct"] < 0]

    k1, k2, k3 = st.columns(3)
    k1.metric("Toneladas, últimos 7 días", f"{semana['ingreso_t'].sum():,.0f}")
    k2.metric("Productos que subieron", len(subieron))
    k3.metric("Productos que bajaron", len(bajaron))
    st.caption(f"Precio por kg: 7 días hasta el {hasta:%d/%m/%Y} frente a los 7 anteriores.")

    izquierda, derecha = st.columns(2)
    with izquierda:
        st.subheader("Mayores subidas")
        barras(subieron.nlargest(10, "variacion_pct"), "variacion_pct",
               "Variación %", "#c0392b")
    with derecha:
        st.subheader("Mayores bajadas")
        barras(bajaron.nsmallest(10, "variacion_pct"), "variacion_pct",
               "Variación %", "#1e8449", orden="x")

# ---------- Página 2 ----------
with precios:
    st.subheader("Evolución del precio por kg")
    con_precio = etiquetar(diario.dropna(subset=["precio_kg"]))
    opciones = sorted(con_precio["etiqueta"].unique())
    elegidos = st.multiselect("Productos (máximo 5)", opciones, opciones[:1],
                              max_selections=5)
    if elegidos:
        st.altair_chart(
            alt.Chart(con_precio[con_precio["etiqueta"].isin(elegidos)])
            .mark_line().encode(
                x=alt.X("fecha:T", title=None),
                y=alt.Y("precio_kg:Q", title="S/ por kg"),
                color=alt.Color("etiqueta:N", title=None),
                tooltip=["etiqueta", "fecha:T", "precio_kg"]),
            width="stretch")

    st.subheader("Precios más inestables")
    st.caption("Coeficiente de variación: cuánto se aleja el precio de su promedio. "
               "Requiere al menos 10 días con dato.")
    barras(estadistica.nlargest(15, "coef_variacion_pct"), "coef_variacion_pct",
           "Coeficiente de variación %", "#8e44ad")

# ---------- Página 3 ----------
with abastecimiento:
    st.subheader("Toneladas ingresadas por mes")
    mensual = (diario.assign(mes=pd.to_datetime(diario["fecha"]).dt.strftime("%Y-%m"))
               .groupby(["mes", "mercado"], as_index=False)["ingreso_t"].sum())
    st.altair_chart(
        alt.Chart(mensual).mark_line(point=True).encode(
            x=alt.X("mes:O", title=None),
            y=alt.Y("ingreso_t:Q", title="Toneladas"),
            color=alt.Color("mercado:N", title="Mercado"),
            tooltip=["mes", "mercado", "ingreso_t"]),
        width="stretch")
    st.caption("Un mes incompleto o con días sin reporte muestra menos toneladas.")

    st.subheader("Productos con más volumen")
    volumen = etiquetar(diario.groupby(["mercado", "producto"], as_index=False)
                        ["ingreso_t"].sum())
    barras(volumen.nlargest(15, "ingreso_t"), "ingreso_t", "Toneladas", "#2471a3")

    st.subheader("¿Con más volumen baja el precio?")
    pares = etiquetar(diario.dropna(subset=["ingreso_t", "precio_kg"]))
    if pares.empty:
        st.info("Sin datos para estos filtros.")
    else:
        # Por defecto, el producto con más volumen
        opciones = (pares.groupby("etiqueta")["ingreso_t"].sum()
                    .sort_values(ascending=False).index.tolist())
        elegido = st.selectbox("Producto", opciones)
        st.altair_chart(
            alt.Chart(pares[pares["etiqueta"] == elegido]).mark_circle(size=60).encode(
                x=alt.X("ingreso_t:Q", title="Toneladas del día"),
                y=alt.Y("precio_kg:Q", title="S/ por kg", scale=alt.Scale(zero=False)),
                tooltip=["fecha:T", "ingreso_t", "precio_kg"]),
            width="stretch")
        fila = estadistica[estadistica["etiqueta"] == elegido]
        if fila.empty or pd.isna(fila["correlacion"].iloc[0]):
            st.caption("No hay suficientes datos para calcular la correlación "
                       "(o es un precio copiado de otra variedad).")
        else:
            st.caption(f"Correlación: {fila['correlacion'].iloc[0]:.2f} (de -1 a 1). "
                       "Cerca de 0 es una relación débil. No demuestra causa.")