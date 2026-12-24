"""Descarga a data/raw/gmml los reportes PDF del GMML que todavía falten.

Uso:  python src/descarga.py
"""
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ANIO_INICIAL = 2026
COLECCION = ("https://www.gob.pe/institucion/midagri/colecciones/"
             "335-reporte-de-ingreso-y-precios-en-el-gran-mercado-mayorista-de-lima")
CARPETA = Path(__file__).resolve().parent.parent / "data" / "raw" / "gmml"
CABECERAS = {"User-Agent": "proyecto-estudiantil-precios-lima/0.1"}
PAUSA = 2  # segundos entre peticiones, para no cargar el servidor

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
         "julio": 7, "agosto": 8, "setiembre": 9, "septiembre": 9, "octubre": 10,
         "noviembre": 11, "diciembre": 12}
ENLACE_MES = re.compile(
    r"informes-publicaciones/.*gran-mercado-mayorista-de-lima.*-("
    + "|".join(MESES) + r")-(\d{4})/?$")
FECHA_EN_NOMBRE = re.compile(r"(\d{2})-(\d{2})-(\d{4})\.pdf")


def pedir(url):
    time.sleep(PAUSA)
    respuesta = requests.get(url, headers=CABECERAS, timeout=60)
    respuesta.raise_for_status()
    return respuesta


def enlaces(html, url_base):
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        yield urljoin(url_base, a["href"])


def buscar_meses():
    """Recorre las páginas de la colección y devuelve {(año, mes): enlace}."""
    meses = {}
    for hoja in range(1, 21):
        url = f"{COLECCION}?sheet={hoja}"
        nuevos = 0
        for enlace in enlaces(pedir(url).text, url):
            hallado = ENLACE_MES.search(enlace.split("?")[0].lower())
            if not hallado:
                continue
            clave = (int(hallado.group(2)), MESES[hallado.group(1)])
            if clave not in meses:
                meses[clave] = enlace
                nuevos += 1
        if nuevos == 0:
            break
    return meses


def buscar_reportes(url):
    """Devuelve ({fecha AAAA-MM-DD: enlace}, [PDF cuyo nombre no tiene fecha])."""
    reportes, sin_fecha = {}, set()
    for enlace in enlaces(pedir(url).text, url):
        if ".pdf" not in enlace.lower():
            continue
        hallado = FECHA_EN_NOMBRE.search(enlace)
        if hallado:
            dia, mes, anio = hallado.groups()
            reportes[f"{anio}-{mes}-{dia}"] = enlace
        else:
            sin_fecha.add(enlace)
    return reportes, sorted(sin_fecha)


def guardar(url, destino):
    contenido = pedir(url).content
    if not contenido.startswith(b"%PDF"):
        raise ValueError("lo descargado no es un PDF")
    temporal = destino.with_suffix(".tmp")
    temporal.write_bytes(contenido)
    temporal.replace(destino)  # así nunca queda un PDF a medias


def main():
    CARPETA.mkdir(parents=True, exist_ok=True)
    meses = {k: v for k, v in buscar_meses().items() if k[0] >= ANIO_INICIAL}
    if not meses:
        sys.exit("ERROR: no se encontraron meses. ¿Cambió la página de MIDAGRI?")

    nuevos, fallos = 0, []
    for (anio, mes), url in sorted(meses.items()):
        reportes, sin_fecha = buscar_reportes(url)
        print(f"{mes:02d}/{anio}: {len(reportes)} reportes publicados")
        for enlace in sin_fecha:
            print(f"  AVISO, PDF sin fecha en el nombre: {enlace}")
        if not reportes:
            fallos.append(f"{mes:02d}/{anio}: página sin reportes")
        for fecha, enlace in sorted(reportes.items()):
            destino = CARPETA / f"{fecha}.pdf"
            if destino.exists():
                continue
            try:
                guardar(enlace, destino)
                nuevos += 1
                print(f"  descargado {destino.name}")
            except (requests.RequestException, ValueError) as error:
                fallos.append(f"{fecha}: {error}")

    print(f"\nMeses revisados: {len(meses)} | PDF nuevos: {nuevos} | "
          f"total en data/raw/gmml: {len(list(CARPETA.glob('*.pdf')))}")
    if fallos:
        print("Fallos:")
        print("\n".join(f"  {f}" for f in fallos))
        sys.exit(1)

if __name__ == "__main__":
    main()