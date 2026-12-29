# Precios mayoristas de Lima

Pipeline automatizado que toma los reportes diarios en PDF de MIDAGRI, los limpia, los valida, los carga en un
modelo estrella en PostgreSQL y los muestra en un dashboard web.

**Dashboard:** https://precios-mayoristas-lima.streamlit.app/

## Qué responde

1. ¿Qué productos subieron o bajaron más frente a la semana anterior?
2. ¿Cómo evolucionó el precio por kg?
3. Cuando ingresa más volumen, ¿baja el precio?
4. ¿Qué productos tienen los precios más inestables?
5. ¿Cuánto volumen ingresa y qué productos pesan más?

## Arquitectura

```mermaid
flowchart LR
    A["MIDAGRI<br/>reportes PDF"] --> B["descarga.py"]
    subgraph GH["GitHub Actions (diario, 6 p. m.)"]
        B --> C["extraccion.py<br/>extrae, limpia<br/>y valida el formato"]
        C --> D["carga.py<br/>carga staging,<br/>valida rangos<br/>y transforma a dw"]
    end
    B -. guarda los PDF .-> R[("Repositorio")]
    subgraph NEON["PostgreSQL en Neon"]
        S["staging"] --> W["dw: modelo estrella,<br/>vistas y funciones"]
    end
    D --> S
    W --> E["Dashboard Streamlit<br/>y reporte PDF"]
    M["Carga manual<br/>de un PDF"] --> S
```

## Transformación y limpieza

El proceso se hace en dos momentos:

1. **Antes de staging** (`extraccion.py`): convierte las tablas del PDF en filas, quita las notas
   `1/` y `2/` y los caracteres ocultos, unifica nombres, corrige erratas y fechas, y marca como
   vacío lo que no tiene dato. La columna "Ayer" permite recuperar días sin reporte.
2. **De staging a dw** (SQL en `carga.py`): convierte los textos a números, asigna las claves de
   fecha, mercado y producto, y decide qué dato prevalece (uno recuperado nunca reemplaza a uno
   oficial o manual).

## Modelo de datos

El grano de la tabla de hechos es **una fila por fecha, mercado y producto**.

```mermaid
erDiagram
    dim_fecha ||--o{ hecho_abastecimiento : "fecha_id"
    dim_mercado ||--o{ hecho_abastecimiento : "mercado_id"
    dim_producto ||--o{ hecho_abastecimiento : "producto_id"

    hecho_abastecimiento {
        int fecha_id PK, FK
        smallint mercado_id PK, FK
        int producto_id PK, FK
        numeric ingreso_t
        text unidad
        numeric equiv_kg
        numeric precio_unidad
        text origen
        timestamptz actualizado_en
    }
    dim_fecha {
        int fecha_id PK
        date fecha
        smallint dia_semana
        smallint semana_iso
        smallint anio_iso
        smallint mes
        smallint anio
    }
    dim_mercado {
        smallint mercado_id PK
        text codigo
        text nombre
    }
    dim_producto {
        int producto_id PK
        text nombre
        text categoria
    }
```

Además:

- `staging.reporte_fila`: las filas ya limpias, todavía como texto, antes de pasar a `dw`.
  Los originales son los PDF guardados en `data/raw/`.
- `dw.registro_carga`: historial de cada carga y sus avisos.

## Calidad de datos

- **Formato:** si cambian las columnas o aparece un producto desconocido, la carga se detiene.
- **Rangos:** cada precio nuevo se compara con la mediana de los últimos 30 datos del producto.
  Un valor imposible detiene la carga; uno inusual se carga y queda como aviso
  (reglas en `config/rangos.csv`).
- **Sin duplicados:** la carga se puede repetir y va en una sola transacción.
- **Trazabilidad:** cada dato es `oficial`, `recuperado` (de la columna "Ayer") o `manual`.

## Carga manual

Sección reservada al administrador, protegida con contraseña, para un reporte que no entró
automáticamente. Valida el PDF antes de guardar y marca los datos como `manual`.

![Carga manual correcta](docs/carga_correcta.png)

![PDF rechazado porque la fecha no coincide](docs/carga_rechazada.png)

## Problemas encontrados en la fuente

| Problema                                                                    | Solución                               |
| --------------------------------------------------------------------------- | -------------------------------------- |
| 25 frutas del MMF no estaban en la lista inicial                            | Se agregaron a `config/productos.csv`  |
| Caracteres `:` ocultos en nombres y números                                 | Se limpian al extraer                  |
| "Papa Cancha" escrito en lugar de "Papa Canchan"                            | Alias                                  |
| Celdas vacías, `...` y `:`                                                  | Se guardan como sin dato, no como cero |
| Una "B" como ingreso de Aguaymanto y "Uva Red Globe" como unidad del Aguaje | Correcciones puntuales                 |
| Tres reportes con la fecha equivocada                                       | Fecha corregida al extraer             |
| Un boletín de huevo publicado entre los reportes                            | Se ignora                              |
| Papa Yungay, Canchan y Unica repiten el precio de otra variedad             | Se excluyen de los rankings            |

## Limitaciones

- Son precios mayoristas, no los de un mercado de barrio.
- El precio por kg es una aproximación según los kilos equivalentes que declara la fuente.
- El GMML no publica sábados ni domingos; el MMF no publica domingos.
- Los datos empiezan en 2026, así que todavía no permiten analizar estacionalidad anual.

## Tecnologías

Python (requests, BeautifulSoup, pdfplumber, psycopg, pandas, Altair, fpdf2), PostgreSQL (Neon),
Streamlit y GitHub Actions.

## Ejecutarlo en local

1. Instala las librerías: `pip install -r requirements.txt`
2. Crea una base PostgreSQL y ejecuta en orden los archivos de `sql/`
   (cambia las contraseñas solo en el editor, nunca en los archivos).
3. Crea un archivo `.env` (no se sube al repositorio) con `DATABASE_URL`,
   `DASHBOARD_DATABASE_URL`, `CARGA_DATABASE_URL` y `CLAVE_CARGA`.
4. Ejecuta:

```bash
python src/descarga.py --todo
python src/extraccion.py --todo
python src/carga.py
streamlit run dashboard/app.py
```

## Pruebas

Comprueban que dos reportes conocidos se lean correctamente, que se rechacen archivos o fechas
que no corresponden y que la validación de rangos funcione. GitHub Actions las ejecuta en cada
`push`, con una base PostgreSQL temporal.

```bash
pip install -r requirements-dev.txt
python -m pytest tests -v
```

En local, las pruebas de rangos se omiten si no se define `TEST_DATABASE_URL`.

## Fuentes

Ministerio de Desarrollo Agrario y Riego del Perú (MIDAGRI):

- [Reporte de ingreso y precios en el Gran Mercado Mayorista de Lima](https://www.gob.pe/institucion/midagri/colecciones/335-reporte-de-ingreso-y-precios-en-el-gran-mercado-mayorista-de-lima)
- [Reporte de ingreso y precios en el Mercado Mayorista de Frutas N° 2](https://www.gob.pe/institucion/midagri/colecciones/14-reporte-de-ingreso-y-precios-en-el-mercado-mayorista-de-frutas-n-2)

Proyecto personal sin relación con la institución.

## Uso de inteligencia artificial

Proyecto desarrollado con apoyo de IA (Claude, de Anthropic) como asistente en la planificación,
el código, el diseño y la documentación.
