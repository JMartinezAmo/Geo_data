# GeoDemographics One 🌍

**Sistema Modular de Datos Sociodemográficos por Código Postal**

Un sistema escalable, basado en Python, para crear un catálogo unificado de datos sociodemográficos organizados por código postal. Diseñado para entornos cloud serverless, con prioridad inicial en España y arquitectura preparada para expansión global.

---

## 🎯 El Problema que Resolvemos

Los datos sociodemográficos oficiales (INE, Catastro, Registros) vienen organizados por **Secciones Censales** (unidades administrativas), pero muchas aplicaciones necesitan estos datos por **Código Postal** (unidades logísticas usadas en comercio, logística, marketing).

**El desafío:** Estas geometrías NO coinciden perfectamente.

**Nuestra solución:** Interpolación espacial mediante **Areal Weighting** para distribuir métricas de una geometría a otra, manteniendo precisión y trazabilidad.

---

## 🏗️ Arquitectura del Sistema

### Componentes Principales

```
GeoDemographics One
│
├── 📦 Core Framework
│   ├── BaseConnector       → Clase abstracta para conectores de datos
│   └── DataManager         → Orquestador de pipeline y almacenamiento Parquet
│
├── 📋 Data Models
│   └── PostalCodeRecord    → Esquema unificado con validación Pydantic
│
├── 🔌 Connectors (España)
│   ├── INEPadronConnector  → Datos de población del INE
│   ├── AEMETConnector      → Datos climáticos de AEMET
│   └── GeoConnector        → Geometrías (CPs, Secciones, Costa)
│
└── ⚙️ Processing Engine
    ├── SpatialInterpolator → Interpolación geoespacial (areal + IDW)
    └── CoastEnricher       → Cálculo de proximidad a costa
```

### Flujo de Datos

```mermaid
graph LR
    A[Fuentes Raw] --> B[Conectores]
    B --> C[Interpolación Espacial]
    C --> D[Enriquecimiento]
    D --> E[Normalización]
    E --> F[Parquet Particionado]
```

---

## 🚀 Quick Start

### 1. Instalación

```bash
# Clonar el repositorio
git clone <repo-url>
cd Geo_data

# Crear entorno virtual
python -m venv venv
source venv/bin/activate  # En Windows: venv\Scripts\activate

# Instalar dependencias
pip install -r requirements.txt
```

### 2. Estructura de Directorios

```
Geo_data/
├── src/
│   ├── core/               # Framework base
│   ├── models/             # Esquemas de datos
│   ├── connectors/         # Conectores por país
│   │   └── spain/          # Conectores España
│   └── engine/             # Motores de procesamiento
├── data/
│   ├── raw/                # Datos crudos descargados
│   └── processed/          # Parquets procesados
├── main.py                 # Pipeline principal
└── requirements.txt
```

### 3. Ejecutar Pipeline

```bash
# Ejecutar pipeline completo con datos dummy
python main.py
```

**Nota:** Por defecto, el sistema genera datos sintéticos (dummy) para demostración. Para usar datos reales:

1. Descarga shapefiles de códigos postales y secciones censales
2. Descarga CSVs del INE
3. Opcional: Obtén API key de AEMET
4. Coloca los archivos en `data/raw/`
5. Ejecuta el pipeline

---

## 📊 Modelo de Datos

### Esquema Unificado: `PostalCodeRecord`

Todos los datos convergen a este esquema estándar:

```python
{
    "postal_code": "28001",              # Código postal
    "metric_key": "population_total",    # Tipo de métrica
    "metric_value": 12543.0,             # Valor numérico
    "year": 2023,                        # Año de referencia
    "source_tag": "INE",                 # Origen del dato
    "quality_flag": "ESTIMATED",         # EXACT | ESTIMATED | PARTIAL
    "country_code": "ES",                # ISO 3166-1 alpha-2
    "metadata": {...},                   # Información adicional
    "created_at": "2024-01-15T10:30:00"  # Timestamp
}
```

### Métricas Soportadas

**Demografía:**
- `population_total`, `population_density`, `age_median`, `households_total`

**Economía:**
- `income_avg`, `income_median`, `unemployment_rate`

**Clima:**
- `temperature_avg`, `precipitation_annual`, `sunshine_hours`

**Geografía:**
- `distance_to_coast_km`, `is_beach_area`, `elevation_m`

---

## 🔧 Uso Avanzado

### Ejemplo 1: Añadir un Nuevo Conector

```python
from src.core import BaseConnector
import pandas as pd

class MiNuevoConector(BaseConnector):
    def __init__(self):
        super().__init__(
            name="MiConector",
            source_tag="MI_FUENTE"
        )

    def get_data(self, **kwargs):
        # Tu lógica de obtención de datos
        url = "https://api.ejemplo.com/data"
        raw_file = self.download_resource(url, "data.csv")
        return self.transform(raw_file)

    def transform(self, raw_data_path, **kwargs):
        # Normalización al formato interno
        df = pd.read_csv(raw_data_path)
        # ... tu lógica de transformación ...
        return df
```

### Ejemplo 2: Consultar Datos Guardados

```python
from src.core import DataManager

dm = DataManager()

# Cargar solo población del INE de 2023
df = dm.load_from_parquet(
    dataset_name="postal_code_data",
    filters=[
        ('year', '=', 2023),
        ('source_tag', '=', 'INE')
    ]
)

# Filtrar por métrica específica
population_df = df[df['metric_key'] == 'population_total']

print(f"Códigos postales con datos: {len(population_df)}")
print(f"Población total España: {population_df['metric_value'].sum():,.0f}")
```

### Ejemplo 3: Interpolación Personalizada

```python
from src.engine import SpatialInterpolator
import geopandas as gpd

# Inicializar interpolador
interpolator = SpatialInterpolator(crs_for_area="EPSG:25830")  # UTM 30N para España

# Cargar geometrías
source_gdf = gpd.read_file("secciones_con_datos.shp")
target_gdf = gpd.read_file("codigos_postales.shp")

# Interpolar múltiples métricas
result = interpolator.interpolate_areal_weighting(
    source_gdf=source_gdf,
    target_gdf=target_gdf,
    value_columns=['population', 'households', 'avg_income'],
    source_id_col='seccion_id',
    target_id_col='postal_code'
)
```

---

## 🌐 Expansión a Otros Países

Para añadir soporte de un nuevo país:

### 1. Crear conectores específicos

```bash
mkdir src/connectors/france
touch src/connectors/france/__init__.py
touch src/connectors/france/insee_connector.py  # Equivalente al INE
```

### 2. Adaptar geometrías

```python
# Las geometrías pueden tener nombres diferentes
# Francia: Code Postal, IRIS (equivalente a sección censal)
# UK: Postcode, Output Area
# USA: ZIP Code, Census Tract
```

### 3. Actualizar esquema si es necesario

```python
# El esquema PostalCodeRecord ya soporta:
# - country_code: Para identificar país
# - postal_code: Longitud flexible (4-10 caracteres)
# - metadata: Para información específica del país
```

---

## 📈 Algoritmos Geoespaciales

### Areal Weighting Interpolation

**Uso:** Métricas extensivas (población, viviendas, vehículos)

**Principio:** Si una sección censal se solapa 50% con CP1 y 50% con CP2, divide su población 50-50.

**Fórmula:**
```
value_target = Σ (value_source * (area_intersección / area_source))
```

**Ventajas:**
- Simple y eficiente
- Conserva totales (suma de CPs = suma de Secciones)
- Funciona bien con distribuciones relativamente homogéneas

**Limitaciones:**
- Asume distribución uniforme dentro de cada geometría
- Menos preciso en áreas con concentraciones (ej: densidad urbana vs rural dentro de misma sección)

### Inverse Distance Weighting (IDW)

**Uso:** Métricas intensivas (temperatura, precio medio, altitud)

**Principio:** El valor en un punto es el promedio ponderado de los k vecinos más cercanos, donde el peso disminuye con la distancia.

**Fórmula:**
```
value = Σ (w_i * value_i) / Σ w_i
donde w_i = 1 / distance_i^p
```

**Ventajas:**
- Apropiado para valores continuos en el espacio
- Suaviza transiciones
- Configurable (k vecinos, exponente p)

**Limitaciones:**
- No conserva totales (no usar para conteos)
- Sensible a la distribución de puntos fuente

---

## 🎓 Decisiones de Diseño

### ¿Por qué Parquet particionado?

**Ventajas:**
1. **Eficiencia:** Columnar, compresión automática (~10x vs CSV)
2. **Escalabilidad:** Lee solo particiones necesarias
3. **Compatibilidad:** Spark, Dask, Pandas, Arrow, BigQuery
4. **Schema enforcement:** Tipos de datos preservados

**Particionado por `year` y `source_tag`:**
```
data/processed/postal_code_data/
├── year=2023/
│   ├── source_tag=INE/
│   │   └── data.parquet
│   ├── source_tag=AEMET/
│   │   └── data.parquet
│   └── source_tag=GEO_COASTLINE/
│       └── data.parquet
└── year=2024/
    └── ...
```

Permite queries eficientes como: *"dame solo datos de INE del 2023"* sin leer todo el dataset.

### ¿Por qué "long format" (estrecho)?

El esquema PostalCodeRecord usa formato largo:

```
postal_code | metric_key           | metric_value
28001       | population_total     | 12543
28001       | temperature_avg      | 15.2
28001       | distance_to_coast_km | 320.5
```

En lugar de formato ancho:

```
postal_code | population_total | temperature_avg | distance_to_coast_km
28001       | 12543            | 15.2            | 320.5
```

**Ventajas formato largo:**
- ✅ Fácil añadir nuevas métricas sin cambiar schema
- ✅ Queries simples: `WHERE metric_key = 'population_total'`
- ✅ Agregar por métrica o fuente
- ✅ Maneja valores nulos de forma natural (simplemente no existe el registro)
- ✅ Trazabilidad por registro (cada métrica tiene su source_tag y quality_flag)

**Desventajas:**
- ⚠️ Más filas (pero Parquet comprime muy bien)
- ⚠️ Requiere pivot para análisis wide (pero Pandas lo hace fácilmente)

### ¿Por qué usar clase abstracta BaseConnector?

**Beneficios del patrón Template Method:**
1. **Consistencia:** Todos los conectores siguen la misma estructura
2. **Reutilización:** Lógica común (HTTP retries, logging) implementada una vez
3. **Testing:** Fácil mockear conectores
4. **Documentación viva:** El código ES la documentación de cómo crear un conector

---

## 🧪 Testing

```bash
# TODO: Añadir tests unitarios
# pytest tests/

# Para testing rápido, el sistema genera datos dummy automáticamente
python main.py  # Usa datos sintéticos si no hay archivos reales
```

---

## 🚧 Roadmap

### Fase 1: Ingesta España (✅ Actual)
- [x] Framework core (BaseConnector, DataManager)
- [x] Modelos de datos (Pydantic)
- [x] Conectores España (INE, AEMET, Geo)
- [x] Interpolación espacial (Areal + IDW)
- [x] Enriquecimiento costero
- [x] Pipeline completo con datos dummy

### Fase 2: Producción España
- [ ] Integración con APIs reales (INE, AEMET)
- [ ] Validación de calidad de datos
- [ ] Tests unitarios y de integración
- [ ] CI/CD pipeline
- [ ] Despliegue serverless (AWS Lambda / GCP Functions)
- [ ] Monitoreo y alertas

### Fase 3: Expansión Multi-país
- [ ] Francia (INSEE, Météo-France)
- [ ] UK (ONS, Met Office)
- [ ] Alemania, Italia, Portugal...
- [ ] Sistema de detección automática de país

### Fase 4: Enriquecimientos Avanzados
- [ ] Puntos de interés (POIs): distancia a hospital, escuela, transporte
- [ ] Datos de movilidad
- [ ] Índices socioeconómicos compuestos
- [ ] Machine Learning para predicción de métricas faltantes

---

## 📚 Recursos y Referencias

### Datos Geoespaciales España

**INE (Instituto Nacional de Estadística):**
- Padrón Municipal: https://www.ine.es/dyngs/INEbase/es/operacion.htm?c=Estadistica_C&cid=1254736177012
- Cartografía censal: https://www.ine.es/ss/Satellite?c=Page&cid=1259952026632

**IGN (Instituto Geográfico Nacional):**
- CartoCiudad: https://www.cartociudad.es/
- Línea de costa: https://www.ign.es/web/ign/portal

**AEMET:**
- API OpenData: https://opendata.aemet.es/

**Correos (Códigos Postales):**
- No siempre público, alternativas:
  - OpenStreetMap / Nominatim
  - Datos comerciales (Geonames, etc.)

### Librerías Python Geoespaciales

- **GeoPandas:** https://geopandas.org/
- **Shapely:** https://shapely.readthedocs.io/
- **PyProj:** https://pyproj4.github.io/pyproj/
- **Rasterio:** https://rasterio.readthedocs.io/ (para datos raster)

### Papers & Metodología

- **Areal Interpolation:** Goodchild, M. F., & Lam, N. S. (1980). Areal interpolation: A variant of the traditional spatial problem
- **IDW:** Shepard, D. (1968). A two-dimensional interpolation function for irregularly-spaced data

---

## 🤝 Contribuir

Este es un proyecto open-source. Contribuciones bienvenidas:

1. Fork el repositorio
2. Crea una rama feature (`git checkout -b feature/nueva-funcionalidad`)
3. Commit cambios (`git commit -m 'Añadir nueva funcionalidad'`)
4. Push a la rama (`git push origin feature/nueva-funcionalidad`)
5. Abre un Pull Request

---

## 📄 Licencia

[Especificar licencia: MIT, Apache 2.0, etc.]

---

## 👥 Autores

GeoDemographics Team

---

## ❓ FAQ

**Q: ¿Por qué no usar una base de datos SQL?**

A: Para un data warehouse analítico, Parquet + almacenamiento cloud (S3, GCS) es:
- Más económico (no requiere servidor DB)
- Más escalable (lectura paralela)
- Compatible con ecosistema Big Data (Spark, Athena, BigQuery)
- Suficiente para nuestro caso de uso (escritura batch, lecturas analíticas)

Para aplicaciones transaccionales (CRUD, baja latencia), sí consideraríamos PostgreSQL/PostGIS.

**Q: ¿Qué tan precisa es la interpolación?**

A: Depende de:
1. **Homogeneidad espacial:** Mejor en áreas urbanas densas, peor en áreas mixtas (urbano-rural)
2. **Resolución de geometrías:** Secciones censales más pequeñas → mejor precisión
3. **Tipo de métrica:** Población funciona bien, variables concentradas (ej: edificio específico) peor

Estimamos **precisión de ~85-95%** para población en áreas urbanas, **70-80%** en áreas mixtas.

**Q: ¿Se pueden interpolar datos categóricos?**

A: Parcialmente. Para categorías con orden (ej: nivel educativo), se puede:
1. Convertir a numérico (1=primaria, 2=secundaria, 3=universitario)
2. Interpolar
3. Redondear al nivel más cercano

Para categorías sin orden (ej: idioma predominante), usar **moda** en lugar de interpolación.

**Q: ¿Funciona el sistema en tiempo real?**

A: No está diseñado para tiempo real. Es un sistema **batch** para actualizaciones periódicas (mensual, trimestral, anual). Para producción serverless, cada ejecución procesaría datos de un periodo/fuente específica.

---

**¿Preguntas? ¿Issues?** Abre un ticket en GitHub Issues.

---

*Construido con ❤️ y GeoPandas*
