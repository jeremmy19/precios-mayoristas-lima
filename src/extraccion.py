"""Lee los PDF de data/raw, los valida y genera data/processed/filas.csv.

Uso:  python src/extraccion.py
Si encuentra errores, los lista en data/processed/errores.txt y no genera el CSV.
"""
import csv
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pdfplumber

RAIZ = Path(__file__).resolve().parent.parent
CRUDOS = RAIZ / "data" / "raw"
SALIDA = RAIZ / "data" / "processed"
PRODUCTOS = RAIZ / "config" / "productos.csv"

MERCADOS = {"gmml": "GMML", "mmf": "MMF2"}  # carpeta: código en la base
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
FECHA = re.compile(r"(\d{1,2})\s+de\s+([a-z]+)\s+(?:de|del)\s+(\d{4})", re.IGNORECASE)
NUMERO = re.compile(r"\d+(\.\d+)?")
SIN_DATO = {":", "", "..."}  # formas en que la fuente deja un valor sin publicar
ALIAS = {"Papa Cancha": "Papa Canchan"}  # nombres mal escritos en la fuente
# Valores sueltos que están mal en la fuente: se guardan como sin dato
ERRATAS = {("mmf/2026-07-11.pdf", "Aguaymanto", "B")}
UNIDADES_CORREGIDAS = {"Uva Red Globe": "Bandeja"}  # texto ajeno en la unidad de Aguaje
# PDF publicados con una fecha equivocada (comprobado con "Ayer" y "Hoy" de los vecinos)
FECHAS_CORREGIDAS = {
    "gmml/2026-09-24.pdf": date(2026, 9, 24),  # la cabecera dice 23
    "mmf/2026-11-17.pdf": date(2026, 11, 16),  # el nombre dice 17
    "mmf/2026-11-30.pdf": date(2026, 11, 28),  # el nombre dice 30
}
IGNORAR = {"gmml/2026-07-13.pdf"}  # es un boletín de precios de huevo
CAMPOS = ["fecha", "mercado", "producto", "ingreso_t", "unidad",
          "equiv_kg", "precio", "origen", "archivo"]


def limpiar(celda):
    return " ".join((celda or "").split())


def sin_marca_oculta(celda):
    """Algunos PDF traen un ':' invisible pegado al número: '174:' es 174."""
    return re.sub(r"(?<=\d):$", "", limpiar(celda))


def numero(celda):
    """Sin dato queda vacío. Cualquier otra cosa debe ser un número."""
    texto = sin_marca_oculta(celda).replace(",", "")
    if texto in SIN_DATO:
        return ""
    if not NUMERO.fullmatch(texto):
        raise ValueError(f"valor no numérico: '{celda}'")
    return texto


def fecha_del_texto(texto):
    for dia, mes, anio in FECHA.findall(texto):
        mes = mes.lower().replace("setiembre", "septiembre")
        if mes in MESES:
            return date(int(anio), MESES.index(mes) + 1, int(dia))
    return None


def leer_pdf(ruta, productos):
    """Devuelve (fecha impresa, {producto: fila}, [errores])."""
    filas, errores, texto = {}, [], ""
    with pdfplumber.open(ruta) as pdf:
        for pagina in pdf.pages:
            texto += (pagina.extract_text() or "") + "\n"
            for tabla in pagina.extract_tables():
                for fila in tabla:
                    nombre = limpiar(fila[0])
                    datos = [sin_marca_oculta(c) for c in fila[1:]]
                    # Las filas de productos tienen números o ':'; los encabezados no
                    con_datos = sum(1 for c in datos
                                    if c == ":" or NUMERO.fullmatch(c.replace(",", "")))
                    nombre = limpiar(re.sub(r"\s*\d/", "", nombre).replace(":", ""))
                    nombre = ALIAS.get(nombre, nombre)
                    if not nombre or (con_datos < 3 and nombre not in productos):
                        continue
                    if len(fila) != 10:
                        errores.append(f"'{nombre}': {len(fila)} columnas en vez de 10")
                        continue
                    if nombre not in productos:
                        errores.append(f"producto desconocido: '{nombre}'")
                    if nombre in filas:
                        errores.append(f"producto repetido: '{nombre}'")
                    filas[nombre] = fila
    if not filas:
        errores.append("no se extrajo ninguna fila")
    return fecha_del_texto(texto), filas, errores


def valores(fila, columna_ingreso, columna_precio, archivo, nombre):
    def leer(columna):
        if (archivo, nombre, limpiar(fila[columna])) in ERRATAS:
            return ""
        return numero(fila[columna])

    return {"ingreso_t": leer(columna_ingreso), "unidad": UNIDADES_CORREGIDAS.get(limpiar(fila[5]), limpiar(fila[5])),
            "equiv_kg": leer(6), "precio": leer(columna_precio),
            "archivo": archivo}


def procesar_mercado(carpeta, productos):
    mercado = MERCADOS[carpeta]
    oficiales, ayeres, errores = {}, {}, []
    rutas = sorted((CRUDOS / carpeta).glob("*.pdf"))
    if rutas and "--todo" not in sys.argv:
        limite = date.fromisoformat(rutas[-1].stem) - timedelta(days=30)
        rutas = [r for r in rutas if date.fromisoformat(r.stem) > limite]
    print(f"{mercado}: leyendo {len(rutas)} PDF")
    for i, ruta in enumerate(rutas, 1):
        if i % 50 == 0:
            print(f"  {i}...")
        archivo = f"{carpeta}/{ruta.name}"
        if archivo in IGNORAR:
            continue
        try:
            impresa, filas, avisos = leer_pdf(ruta, productos)
            fecha = FECHAS_CORREGIDAS.get(archivo)
            if fecha is None:
                fecha = date.fromisoformat(ruta.stem)
                if impresa != fecha:
                    avisos.append(f"la fecha impresa ({impresa}) no coincide con el nombre")
            if fecha in oficiales:
                avisos.append(f"ya hay otro reporte del {fecha}")
            hoy, ayer = {}, {}
            for nombre, fila in filas.items():
                try:
                    hoy[nombre] = valores(fila, 2, 8, archivo, nombre)
                    ayer[nombre] = valores(fila, 1, 7, archivo, nombre)
                except ValueError as error:
                    avisos.append(f"'{nombre}': {error}")
        except Exception as error:  # un PDF dañado no debe cortar la revisión
            errores.append(f"{archivo}: {error}")
            continue
        errores += [f"{archivo}: {a}" for a in avisos]
        oficiales[fecha] = hoy
        ayeres[fecha - timedelta(days=1)] = ayer
    return mercado, oficiales, ayeres, errores


def comparar(oficiales, ayeres):
    """Qué porcentaje de 'Ayer' coincide con el 'Hoy' oficial del mismo día."""
    total = iguales = 0
    for fecha in oficiales.keys() & ayeres.keys():
        for nombre in oficiales[fecha].keys() & ayeres[fecha].keys():
            total += 1
            iguales += oficiales[fecha][nombre]["precio"] == ayeres[fecha][nombre]["precio"]
    return f"{100 * iguales / total:.1f}% de {total}" if total else "sin datos"


def main():
    with open(PRODUCTOS, encoding="utf-8-sig", newline="") as f:
        productos = {fila["nombre"] for fila in csv.DictReader(f)}

    SALIDA.mkdir(parents=True, exist_ok=True)
    filas, errores = [], []
    for carpeta in MERCADOS:
        mercado, oficiales, ayeres, fallos = procesar_mercado(carpeta, productos)
        errores += fallos
        if not oficiales:
            errores.append(f"{mercado}: no hay reportes en data/raw/{carpeta}")
            continue

        recuperados = {f: v for f, v in ayeres.items()
                       if f not in oficiales and f.year >= min(oficiales).year}
        for origen, dias in (("oficial", oficiales), ("recuperado", recuperados)):
            for fecha, datos in dias.items():
                for nombre, v in datos.items():
                    filas.append({"fecha": fecha.isoformat(), "mercado": mercado,
                                  "producto": nombre, "origen": origen, **v})

        cubiertas = oficiales.keys() | recuperados.keys()
        dia, huecos = min(cubiertas), []
        while dia <= max(cubiertas):
            descanso = {5, 6} if mercado == "GMML" else {6}
            if dia not in cubiertas and dia.weekday() not in descanso:
                huecos.append(dia.isoformat())
            dia += timedelta(days=1)
        print(f"  oficiales: {len(oficiales)} días | recuperados: {len(recuperados)}")
        print(f"  precio 'Ayer' igual al 'Hoy' oficial: {comparar(oficiales, ayeres)}")
        print(f"  días sin dato (sin contar descansos): {len(huecos)}")
        if huecos:
            print("   ", ", ".join(huecos))

    destino, informe = SALIDA / "filas.csv", SALIDA / "errores.txt"
    destino.unlink(missing_ok=True)
    informe.unlink(missing_ok=True)
    if errores:
        informe.write_text("\n".join(errores), encoding="utf-8")
        desconocidos = Counter(e.split(": ", 1)[1] for e in errores if "desconocido" in e)
        print(f"\nDETENIDO: {len(errores)} errores (detalle en data/processed/errores.txt)")
        for texto, veces in desconocidos.most_common():
            print(f"  {texto} ({veces} PDF)")
        for texto in [e for e in errores if "desconocido" not in e][:15]:
            print(f"  {texto}")
        sys.exit(1)

    filas.sort(key=lambda f: (f["fecha"], f["mercado"], f["producto"]))
    with open(destino, "w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS)
        escritor.writeheader()
        escritor.writerows(filas)
    print(f"\nOK: {len(filas)} filas en data/processed/filas.csv")


if __name__ == "__main__":
    main()