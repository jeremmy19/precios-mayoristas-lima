"""Dashboard de precios mayoristas de Lima.

Uso:  streamlit run dashboard/app.py
"""
import base64
import hmac
import logging
import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import altair as alt
import pandas as pd
import psycopg
import streamlit as st
from dotenv import load_dotenv

from carga_manual import ReporteRechazado, cargar_pdf
from reporte import generar

RAIZ = Path(__file__).resolve().parent.parent
MERCADOS = {"Todos": None, "GMML": "GMML", "MMF (frutas)": "MMF2"}
CATEGORIAS = ["Todas", "Frutas", "Hortalizas", "Legumbres", "Tubérculos y raíces"]

st.set_page_config(page_title="Precios mayoristas de Lima", layout="wide",
                   initial_sidebar_state="auto")


def secreto(nombre):
    """Lee de .env (en tu PC) o de "Secrets" (en Streamlit Community Cloud)."""
    load_dotenv(RAIZ / ".env")
    valor = os.environ.get(nombre)
    if not valor:
        try:
            valor = st.secrets[nombre]
        except (KeyError, FileNotFoundError):
            valor = None
    return valor


def cadena_conexion():
    url = secreto("DASHBOARD_DATABASE_URL")
    if not url:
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


# ---------- Estilo ----------
AZUL, VERDE, NARANJA, MORADO = "#3b82f6", "#22c55e", "#f59e0b", "#a855f7"
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic"]

st.html("""<style>
.block-container { max-width: 100%; padding: 3.2rem 2rem 2rem; }
/* La franja superior de Streamlit no debe tapar el título */
[data-testid="stHeader"] { background: transparent; pointer-events: none; }
[data-testid="stHeader"] button { pointer-events: auto; }
/* Barra lateral: ancho fijo, botón de ocultar siempre visible y sin barra de desplazamiento */
[data-testid="stSidebar"][data-collapsed="false"] {
  width: 270px !important; min-width: 270px !important; max-width: 270px !important; }
[data-testid="stSidebarResizeHandle"], div:has(> [data-testid="stSidebarResizeHandle"]) {
  display: none !important; }
[data-testid="stSidebarCollapseButton"] { visibility: visible !important;
  display: inline !important; opacity: 1 !important; }
[data-testid="stSidebarContent"] { scrollbar-width: none; }
[data-testid="stSidebarContent"]::-webkit-scrollbar { display: none; }
[data-testid="stSidebarUserContent"] { padding-bottom: 1rem; }
[data-testid="stSidebar"] hr { margin: .4rem 0; }
[class*="st-key-tarjeta"] { background: #121c31; }
[data-testid="stSidebar"] a { border-radius: .6rem; padding: .3rem .7rem; }
[data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"] { gap: .45rem; }
[data-testid="stSidebar"] a[aria-current="page"] {
  background: linear-gradient(90deg, #1d4ed8aa, #1d4ed833);
  box-shadow: inset 3px 0 0 #3b82f6; }
.marca { display: flex; gap: .7rem; align-items: center; margin-bottom: .6rem; }
.marca b { display: block; font-size: 1.05rem; line-height: 1.2; }
.marca span, .menu { color: #8fa1c2; font-size: .8rem; }
.menu { letter-spacing: .08em; font-weight: 600; margin-top: .4rem; }
.encabezado { border-left: 5px solid #3b82f6; padding-left: 1rem; }
.encabezado h1 { font-size: 2.1rem; margin: 0; padding: 0; }
.encabezado p { color: #9fb0cf; margin: 0; }
.tarjeta-titulo { font-size: 1.15rem; font-weight: 700; border-left: 4px solid;
  padding-left: .7rem; }
.kpi { display: flex; gap: .9rem; align-items: center; }
.kpi .icono { width: 48px; height: 48px; border-radius: 50%; flex: none; color: #fff;
  font-size: 1.5rem; display: flex; align-items: center; justify-content: center; }
.kpi small { color: #c3d0e8; font-size: .85rem; display: block; }
.kpi strong { font-size: 2rem; line-height: 1.15; display: block; }
.kpi em { color: #9fb0cf; font-size: .8rem; font-style: normal; }
.linea { width: 100%; height: 46px; display: block; margin-top: .4rem; }
.nota { display: flex; gap: 1.2rem; padding: .4rem .2rem; }
.nota .icono { width: 56px; height: 56px; border-radius: 50%; flex: none; font-size: 1.6rem;
  display: flex; align-items: center; justify-content: center; }
.nota h3 { margin: 0 0 .4rem; padding: 0; font-size: 1.2rem; }
.nota ul { margin: 0; } .nota li { margin: .25rem 0; }
</style>""")


def encabezado(titulo, subtitulo):
    st.html(f'<div class="encabezado"><h1>{titulo}</h1><p>{subtitulo}</p></div>')


def tarjeta(clave, titulo=None, color=AZUL):
    caja = st.container(border=True, key=f"tarjeta_{clave}", height="stretch")
    if titulo:
        caja.html(f'<div class="tarjeta-titulo" style="border-color:{color}">{titulo}</div>')
    return caja


def etiquetar(tabla):
    """Distingue el mismo producto en mercados distintos."""
    return tabla.assign(etiqueta=tabla["producto"] + " (" + tabla["mercado"] + ")")


def dibujar(grafico):
    st.altair_chart(grafico.configure(background="transparent")
                    .configure_view(strokeWidth=0), width="stretch")


def barras(tabla, columna, titulo, color, orden="-x", alto=300):
    if tabla.empty:
        st.info("Sin datos para estos filtros.")
        return
    base = alt.Chart(tabla).encode(
        x=alt.X(f"{columna}:Q", title=titulo),
        y=alt.Y("etiqueta:N", sort=orden, title=None, axis=alt.Axis(labelLimit=230)),
        tooltip=[alt.Tooltip("etiqueta", title="Producto"),
                 alt.Tooltip(f"{columna}:Q", title=titulo, format=",.1f")])
    dibujar(base.mark_bar(color=color, cornerRadiusEnd=3).properties(height=alto))


def imagen_svg(svg, clase="", estilo=""):
    """st.html elimina las etiquetas <svg>, así que se insertan como imagen."""
    datos = base64.b64encode(svg.encode()).decode()
    return f'<img class="{clase}" style="{estilo}" src="data:image/svg+xml;base64,{datos}">'


def linea_kpi(valores, color):
    """Línea pequeña de una tarjeta, dibujada en SVG."""
    if len(valores) < 2:
        return ""
    minimo, rango = min(valores), (max(valores) - min(valores)) or 1
    puntos = " ".join(f"{i * 300 / (len(valores) - 1):.1f},{42 - 36 * (v - minimo) / rango:.1f}"
                      for i, v in enumerate(valores))
    return imagen_svg(
           f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 46" '
           f'preserveAspectRatio="none">'
            f'<polygon points="0,46 {puntos} 300,46" fill="{color}" opacity=".16"/>'
            f'<polyline points="{puntos}" fill="none" stroke="{color}" stroke-width="2.5" '
            f'vector-effect="non-scaling-stroke"/></svg>', "linea")


def kpi(clave, icono, color, titulo, valor, detalle, serie):
    with tarjeta(clave):
        st.html(f'<div class="kpi"><div class="icono" style="background:{color}">{icono}</div>'
                f'<div><small>{titulo}</small><strong>{valor}</strong><em>{detalle}</em></div>'
                f'</div>{linea_kpi(serie, color)}')


def limites():
    ultimas = consultar("SELECT mercado, min(fecha) AS desde, max(fecha) AS hasta "
                        "FROM dw.v_diario GROUP BY mercado ORDER BY mercado")
    return ultimas, ultimas["desde"].min(), ultimas["hasta"].max()


# ---------- Filtros comunes ----------
def filtrar(tabla, f):
    if f["mercado"]:
        tabla = tabla[tabla["mercado"] == f["mercado"]]
    if f["categoria"] != "Todas":
        tabla = tabla[tabla["categoria"] == f["categoria"]]
    return tabla


def filtros():
    """Dibuja los filtros y devuelve lo elegido junto con los datos del periodo."""
    ultimas, primera, ultima = limites()
    st.session_state.setdefault("desde", primera)
    st.session_state.setdefault("hasta", ultima)
    c1, c2, c3, c4 = st.columns(4)
    nombre = c1.selectbox("Mercado", list(MERCADOS), key="mercado")
    categoria = c2.selectbox("Categoría", CATEGORIAS, key="categoria")
    desde = c3.date_input("Desde", min_value=primera, max_value=ultima,
                          format="DD/MM/YYYY", key="desde")
    hasta = c4.date_input("Hasta", min_value=primera, max_value=ultima,
                          format="DD/MM/YYYY", key="hasta")
    if desde > hasta:
        st.warning("La fecha 'Desde' es posterior a 'Hasta'.")
        st.stop()
    st.caption(":material/info: Último dato: " + " · ".join(
        f"{u.mercado}: {u.hasta:%d/%m/%Y}" for u in ultimas.itertuples())
        + ". Sin información: GMML sábados (y domingos no recuperados), MMF domingos no "
          "recuperados, y algunos feriados o días sin reporte. Fuente: MIDAGRI.")
    f = {"mercado": MERCADOS[nombre], "categoria": categoria, "desde": desde, "hasta": hasta}
    f["diario"] = filtrar(consultar(
        "SELECT fecha, mercado, categoria, producto, ingreso_t, precio_kg "
        "FROM dw.v_diario WHERE fecha BETWEEN %s AND %s ORDER BY fecha", (desde, hasta)), f)
    if f["diario"].empty:
        st.info("No hay datos para estos filtros.")
        st.stop()
    return f


def estadisticas(f):
    return etiquetar(filtrar(consultar(
        "SELECT * FROM dw.fn_estadistica_producto(%s, %s)", (f["desde"], f["hasta"])), f))


# ---------- Página: Resumen ----------
def pagina_resumen():
    encabezado("Resumen", "Lo que cambió en la última semana")
    f = filtros()
    hasta = f["hasta"]

    # 8 semanas hacia atrás desde 'Hasta' (aunque 'Desde' sea más reciente)
    ingresos = filtrar(consultar(
        "SELECT fecha, mercado, categoria, ingreso_t FROM dw.v_diario "
        "WHERE fecha > %s AND fecha <= %s", (hasta - timedelta(days=56), hasta)), f)
    inicio = limites()[1]
    semanas = [i for i in range(7, -1, -1) if hasta - timedelta(days=7 * i + 6) >= inicio]
    toneladas = [ingresos[(ingresos["fecha"] > hasta - timedelta(days=7 * (i + 1)))
                          & (ingresos["fecha"] <= hasta - timedelta(days=7 * i))]
                 ["ingreso_t"].sum() for i in semanas]

    cortes = filtrar(consultar(
        "SELECT c.corte, v.* FROM (SELECT %s::date - 7 * i AS corte "
        "FROM generate_series(0, 7) AS i) c "
        "CROSS JOIN LATERAL dw.fn_variacion_semanal(c.corte) v", (hasta,)), f)
    por_corte = cortes.groupby("corte")["variacion_pct"]
    serie_sube = por_corte.apply(lambda v: int((v > 0).sum())).sort_index().tolist()
    serie_baja = por_corte.apply(lambda v: int((v < 0).sum())).sort_index().tolist()

    variacion = etiquetar(cortes[cortes["corte"] == hasta])
    subieron = variacion[variacion["variacion_pct"] > 0]
    bajaron = variacion[variacion["variacion_pct"] < 0]
    total = len(variacion) or 1

    actual = toneladas[-1] if toneladas else 0
    anterior = toneladas[-2] if len(toneladas) > 1 else 0
    cambio = (f"{100 * (actual - anterior) / anterior:+.1f}% frente a los 7 días anteriores"
              if anterior else "sin semana anterior para comparar")

    k1, k2, k3 = st.columns(3)
    with k1:
        kpi("k1", "⚖", AZUL, "Toneladas, últimos 7 días", f"{actual:,.0f}", cambio, toneladas)
    with k2:
        kpi("k2", "↑", NARANJA, "Productos que subieron", len(subieron),
            f"{100 * len(subieron) / total:.0f}% de los comparados", serie_sube)
    with k3:
        kpi("k3", "↓", VERDE, "Productos que bajaron", len(bajaron),
            f"{100 * len(bajaron) / total:.0f}% de los comparados", serie_baja)
    st.caption(f"Las líneas muestran las últimas 8 semanas. Precio por kg: 7 días hasta el "
               f"{hasta:%d/%m/%Y} frente a los 7 anteriores.")

    izquierda, derecha = st.columns(2)
    with izquierda, tarjeta("suben", "Mayores subidas", NARANJA):
        barras(subieron.nlargest(10, "variacion_pct"), "variacion_pct", "Variación %", NARANJA)
    with derecha, tarjeta("bajan", "Mayores bajadas", VERDE):
        barras(bajaron.nsmallest(10, "variacion_pct"), "variacion_pct", "Variación %",
               VERDE, orden="x")


# ---------- Página: Precios ----------
def pagina_precios():
    encabezado("Precios", "Evolución e inestabilidad del precio por kg")
    f = filtros()
    with tarjeta("evolucion", "Evolución del precio por kg"):
        con_precio = etiquetar(f["diario"].dropna(subset=["precio_kg"]))
        opciones = sorted(con_precio["etiqueta"].unique())
        previos = [p for p in st.session_state.get("productos", []) if p in opciones]
        st.session_state["productos"] = previos or opciones[:1]
        elegidos = st.multiselect("Productos (máximo 5)", opciones, max_selections=5,
                                  key="productos")
        if elegidos:
            dibujar(alt.Chart(con_precio[con_precio["etiqueta"].isin(elegidos)])
                    .mark_line().encode(
                        x=alt.X("fecha:T", title=None,
                                axis=alt.Axis(format="%d/%m", tickCount=12)),
                        y=alt.Y("precio_kg:Q", title="S/ por kg", scale=alt.Scale(zero=False)),
                        color=alt.Color("etiqueta:N", title=None,
                                        legend=alt.Legend(orient="top", labelLimit=250)),
                        tooltip=[alt.Tooltip("etiqueta:N", title="Producto"),
                                 alt.Tooltip("fecha:T", title="Fecha", format="%d/%m/%Y"),
                                 alt.Tooltip("precio_kg:Q", title="S/ por kg", format=",.2f")])
                    .properties(height=280))

    with tarjeta("inestables", "Precios más inestables", MORADO):
        st.caption("Coeficiente de variación: cuánto se aleja el precio de su promedio. "
                   "Requiere al menos 10 días con dato.")
        barras(estadisticas(f).nlargest(15, "coef_variacion_pct"), "coef_variacion_pct",
               "Coeficiente de variación %", MORADO, alto=380)


# ---------- Página: Abastecimiento ----------
def pagina_abastecimiento():
    encabezado("Abastecimiento", "Cuánto ingresa a los mercados y qué efecto tiene en el precio")
    f = filtros()
    diario = f["diario"]
    with tarjeta("mensual", "Toneladas ingresadas por mes"):
        mensual = (diario.assign(mes=pd.to_datetime(diario["fecha"]).dt.to_period("M"))
                   .groupby(["mes", "mercado"], as_index=False)["ingreso_t"].sum()
                   .sort_values("mes"))
        mensual["mes"] = [f"{MESES[m.month - 1]} {m.year}" for m in mensual["mes"]]
        dibujar(alt.Chart(mensual).mark_line(point=True).encode(
            x=alt.X("mes:O", title=None, sort=list(mensual["mes"].unique()),
                    axis=alt.Axis(labelAngle=0)),
            y=alt.Y("ingreso_t:Q", title="Toneladas"),
            color=alt.Color("mercado:N", title=None, legend=alt.Legend(orient="top")),
            tooltip=[alt.Tooltip("mes:O", title="Mes"),
                     alt.Tooltip("mercado:N", title="Mercado"),
                     alt.Tooltip("ingreso_t:Q", title="Toneladas", format=",.0f")])
            .properties(height=200))
        st.caption("Un mes incompleto o con días sin reporte muestra menos toneladas.")

    izquierda, derecha = st.columns(2)
    with izquierda, tarjeta("volumen", "Productos con más volumen"):
        volumen = etiquetar(diario.groupby(["mercado", "producto"], as_index=False)
                            ["ingreso_t"].sum())
        barras(volumen.nlargest(15, "ingreso_t"), "ingreso_t", "Toneladas", AZUL, alto=380)
    with derecha, tarjeta("relacion", "¿Con más volumen baja el precio?", MORADO):
        pares = etiquetar(diario.dropna(subset=["ingreso_t", "precio_kg"]))
        if pares.empty:
            st.info("Sin datos para estos filtros.")
            return
        # Por defecto, el producto con más volumen
        opciones = (pares.groupby("etiqueta")["ingreso_t"].sum()
                    .sort_values(ascending=False).index.tolist())
        elegido = st.selectbox("Producto", opciones)
        dibujar(alt.Chart(pares[pares["etiqueta"] == elegido])
                .mark_circle(size=55, color=AZUL).encode(
                    x=alt.X("ingreso_t:Q", title="Toneladas del día",
                            scale=alt.Scale(zero=False)),
                    y=alt.Y("precio_kg:Q", title="S/ por kg", scale=alt.Scale(zero=False)),
                    tooltip=[alt.Tooltip("fecha:T", title="Fecha", format="%d/%m/%Y"),
                             alt.Tooltip("ingreso_t:Q", title="Toneladas del día",
                                         format=",.0f"),
                             alt.Tooltip("precio_kg:Q", title="S/ por kg", format=",.2f")])
                .properties(height=295))
        estadistica = estadisticas(f)
        fila = estadistica[estadistica["etiqueta"] == elegido]
        if fila.empty or pd.isna(fila["correlacion"].iloc[0]):
            st.caption("No hay suficientes datos para calcular la correlación "
                       "(o es un precio copiado de otra variedad).")
        else:
            st.caption(f"Correlación: {fila['correlacion'].iloc[0]:.2f} (de -1 a 1). "
                       "Cerca de 0 es una relación débil. No demuestra causa.")


# ---------- Página: Reporte PDF ----------
def pagina_reporte():
    encabezado("Reporte PDF", "Descarga el resumen de un día")
    _, primera, ultima = limites()
    izquierda, derecha = st.columns([2, 3])
    with izquierda, tarjeta("elegir", "Elige el día"):
        dia = st.date_input("Fecha del reporte", ultima, min_value=primera, max_value=ultima,
                            format="DD/MM/YYYY")
        datos = consultar(
            "SELECT mercado, count(*) AS productos, sum(ingreso_t) AS toneladas, "
            "bool_or(origen = 'recuperado') AS recuperado FROM dw.v_diario "
            "WHERE fecha = %s GROUP BY mercado ORDER BY mercado", (dia,))
        url = cadena_conexion()
        # El PDF se genera recién al hacer clic
        st.download_button("Descargar PDF", data=lambda: generar(url, dia),
                           file_name=f"reporte_{dia}.pdf", mime="application/pdf",
                           on_click="ignore", width="stretch", type="primary",
                           icon=":material/download:", disabled=datos.empty)
        st.caption("Incluye los dos mercados: subidas, bajadas, precios e ingreso del día.")
    with derecha, tarjeta("contenido", f"Datos del {dia:%d/%m/%Y}", VERDE):
        if datos.empty:
            st.warning("No hay datos de ese día. Elige otra fecha.")
        sin_datos = {"GMML", "MMF2"} - set(datos["mercado"])
        if not datos.empty:
            for mercado in sorted(sin_datos):
                st.info(f"{mercado}: sin datos ese día.")
        for fila in datos.itertuples():
            st.markdown(f"**{fila.mercado}**" + (" · datos recuperados" if fila.recuperado else ""))
            a, b = st.columns(2)
            a.metric("Productos", fila.productos)
            b.metric("Toneladas", "-" if pd.isna(fila.toneladas) else f"{fila.toneladas:,.0f}")


# ---------- Página: Notas ----------
NOTAS = [
    ("tarjeta_datos", "ℹ️", AZUL, "Sobre los datos", [
        "<b>Fuente:</b> reportes diarios en PDF de MIDAGRI, desde enero de 2026.",
        "<b>Mercados:</b> Gran Mercado Mayorista de Lima (GMML) y Mercado Mayorista de "
        "Frutas N° 2 (MMF).",
        "<b>Precios mayoristas</b>, no los de un mercado de barrio.",
        "<b>Precio por kg:</b> precio de la unidad de venta (atado, cajón, docena...) dividido "
        "entre los kilos equivalentes que declara la fuente. Es una aproximación."]),
    ("tarjeta_dias", "📅", MORADO, "Días sin información", [
        "El GMML no publica sábados ni domingos; el MMF no publica domingos.",
        "Un día sin reporte se recupera de la columna «Ayer» del reporte siguiente y queda "
        "marcado como <b>recuperado</b>. El sábado del GMML no se puede recuperar.",
        "Algunos feriados y otros días no tienen dato.",
        "Los totales de ambos mercados están incompletos cuando uno de ellos no tiene datos."]),
    ("tarjeta_leer", "💡", VERDE, "Cómo leer los gráficos", [
        "Según la fuente, Papa Yungay usa el precio de Papa Blanca, y Papa Canchan y Papa Unica "
        "el de Papa Color. Esas tres no entran en los rankings de variación e inestabilidad.",
        "La correlación entre volumen y precio no demuestra que uno cause el otro.",
        "La fuente tiene algunas erratas y reportes mal fechados, que se corrigen al cargar."]),
]


def pagina_notas():
    encabezado("Notas", "Lo que conviene saber antes de leer los datos")
    for clave, icono, color, titulo, puntos in NOTAS:
        with st.container(border=True, key=clave):
            st.html(f'<div class="nota"><div class="icono" style="background:{color}33">{icono}'
                    f'</div><div><h3 style="color:{color}">{titulo}</h3><ul>'
                    + "".join(f"<li>{p}</li>" for p in puntos) + "</ul></div></div>")


# ---------- Página: Carga manual ----------
def pagina_carga():
    encabezado("Carga manual", "Para el administrador: un reporte que no entró automáticamente")
    izquierda, derecha = st.columns([3, 2])
    with derecha, tarjeta("reglas", "Antes de cargar", MORADO):
        st.markdown("""
- Usa el PDF **original de MIDAGRI** del GMML o del MMF.
- La fecha elegida debe ser la que está impresa en el PDF.
- No se reemplazan días que ya tienen datos oficiales.
- Si algo no pasa la validación, **no se guarda nada**.
- Los datos quedan marcados como **manual**.
""")
    with izquierda, tarjeta("formulario", "Cargar un reporte"):
        clave_real = secreto("CLAVE_CARGA")
        url_carga = secreto("CARGA_DATABASE_URL")
        if not clave_real or not url_carga:
            st.info("La carga manual no está configurada.")
            return
        clave = st.text_input("Contraseña", type="password")
        if not clave:
            return
        if not hmac.compare_digest(clave.encode(), clave_real.encode()):
            st.error("Contraseña incorrecta.")
            return
        with st.form("carga", border=False):
            c1, c2 = st.columns(2)
            nombre_mercado = c1.selectbox("Mercado del reporte", ["GMML", "MMF (frutas)"])
            fecha_reporte = c2.date_input("Fecha del reporte", format="DD/MM/YYYY")
            pdf = st.file_uploader("PDF del reporte", type="pdf")
            enviar = st.form_submit_button("Validar y cargar", type="primary",
                                           icon=":material/cloud_upload:")
        if enviar and pdf is None:
            st.warning("Falta elegir el PDF.")
        elif enviar:
            try:
                mensaje = cargar_pdf(url_carga, pdf.getvalue(),
                                     MERCADOS[nombre_mercado], fecha_reporte)
            except ReporteRechazado as error:
                st.error(f"No se cargó nada. {error}")
            except Exception:
                logging.exception("Fallo en la carga manual")  # detalle solo en los registros
                st.error("No se pudo completar la carga y no se guardó nada. "
                         "Inténtalo de nuevo en unos minutos.")
            else:
                st.cache_data.clear()
                st.success(mensaje)


# ---------- Página: Actualizaciones ----------
def pagina_actualizaciones():
    encabezado("Actualizaciones", "Cada carga de datos y los reportes nuevos que trajo")
    registro = consultar(
        "SELECT ejecutado_en AT TIME ZONE 'America/Lima' AS momento, tipo, fechas_gmml, "
        "fechas_mmf, filas_cambiadas, avisos FROM dw.registro_carga "
        "ORDER BY ejecutado_en DESC LIMIT 200")
    if registro.empty:
        st.info("Todavía no hay cargas registradas. Aparecerán desde la próxima ejecución.")
        return

    def fechas(lista):
        return ", ".join(f"{f:%d/%m/%Y}" for f in lista) if lista else "Sin reporte nuevo"

    ultimas = limites()[0]
    k1, k2, k3 = st.columns(3)
    with k1, tarjeta("ult"):
        st.metric("Última actualización", f"{registro['momento'].iloc[0]:%d/%m/%Y %H:%M}")
    for columna, fila in zip((k2, k3), ultimas.itertuples()):
        with columna, tarjeta(f"mercado_{fila.mercado}"):
            st.metric(f"Último dato {fila.mercado}", f"{fila.hasta:%d/%m/%Y}")

    with tarjeta("historial", "Historial de cargas"):
        tabla = pd.DataFrame({
            "Fecha y hora (Lima)": registro["momento"].dt.strftime("%d/%m/%Y %H:%M"),
            "Tipo": registro["tipo"],
            "Reporte nuevo GMML": registro["fechas_gmml"].map(fechas),
            "Reporte nuevo MMF": registro["fechas_mmf"].map(fechas),
            "Filas nuevas o corregidas": registro["filas_cambiadas"],
            "Avisos": registro["avisos"].map(len),
        })
        st.dataframe(tabla, hide_index=True, width="stretch")
        st.caption("Si un día no aparece, la carga automática no terminó: el detalle está en "
                   "la pestaña Actions del repositorio.")

    with tarjeta("avisos", "Valores inusuales para revisar", NARANJA):
        avisos = [(f"{r.momento:%d/%m/%Y %H:%M}", a)
                  for r in registro.itertuples() for a in r.avisos]
        if avisos:
            st.dataframe(pd.DataFrame(avisos, columns=["Carga", "Detalle"]),
                         hide_index=True, width="stretch")
        else:
            st.success("Ninguna carga registrada tiene valores inusuales.")
        st.caption("Se guardan en la base, pero conviene compararlos con el reporte original. "
                   "Las reglas están en config/rangos.csv.")


# ---------- Menú lateral ----------
# Streamlit borra el valor de un filtro al cambiar de página si no se vuelve a guardar
for clave in ("mercado", "categoria", "desde", "hasta", "productos"):
    if clave in st.session_state:
        st.session_state[clave] = st.session_state[clave]

graficos = [
    st.Page(pagina_resumen, title="Resumen", icon=":material/home:", url_path="resumen",
            default=True),
    st.Page(pagina_precios, title="Precios", icon=":material/sell:", url_path="precios"),
    st.Page(pagina_abastecimiento, title="Abastecimiento", icon=":material/local_shipping:",
            url_path="abastecimiento"),
]
historial = [
    st.Page(pagina_actualizaciones, title="Actualizaciones", icon=":material/history:",
            url_path="actualizaciones"),
]
herramientas = [
    st.Page(pagina_notas, title="Notas", icon=":material/description:", url_path="notas"),
    st.Page(pagina_reporte, title="Reporte PDF", icon=":material/download:", url_path="reporte"),
    st.Page(pagina_carga, title="Carga manual", icon=":material/cloud_upload:",
            url_path="carga"),
]
pagina = st.navigation(graficos + historial + herramientas, position="hidden")

with st.sidebar:
    logo = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#3b82f6">'
            '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 8c2 3 14 3 16 0v4c-2 3-14 3-16 0z"/>'
            '<path d="M4 15c2 3 14 3 16 0v4c-2 3-14 3-16 0z"/></svg>')
    st.html('<div class="marca">' + imagen_svg(logo, estilo="width:38px;height:38px") +
            '<div><b>Precios mayoristas</b><span>Lima · datos de MIDAGRI</span></div></div>')
    st.html('<div class="menu">GRÁFICOS</div>')
    for p in graficos:
        st.page_link(p)
    st.divider()
    st.html('<div class="menu">SEGUIMIENTO</div>')
    for p in historial:
        st.page_link(p)
    st.divider()
    st.html('<div class="menu">HERRAMIENTAS</div>')
    for p in herramientas:
        st.page_link(p)
    st.divider()
    try:
        st.caption(f"Datos hasta el {limites()[2]:%d/%m/%Y}")
    except Exception:
        logging.exception("No se pudo leer la última fecha")

# El detalle técnico va a los registros; el visitante ve un mensaje claro
try:
    pagina.run()
except Exception:
    logging.exception("Fallo al mostrar la página")
    st.error("No pudimos mostrar esta información en este momento. "
             "Vuelve a intentarlo en unos minutos.")