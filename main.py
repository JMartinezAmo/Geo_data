"""
GeoDemographics One - Main Pipeline

Este script demuestra el flujo completo del sistema:
1. Carga de datos crudos (INE, AEMET, geometrías)
2. Interpolación espacial (Secciones Censales -> Códigos Postales)
3. Enriquecimiento con información costera
4. Normalización al esquema unificado
5. Guardado en Parquet particionado

Uso:
    python main.py

Para producción, este script se convertiría en una función serverless
(AWS Lambda, Google Cloud Functions, etc.)
"""

import logging
from pathlib import Path
import pandas as pd
import geopandas as gpd

# Imports del sistema
from src.core import DataManager
from src.connectors.spain import INEPadronConnector, AEMETConnector, GeoConnector
from src.engine import SpatialInterpolator, CoastEnricher
from src.models import PostalCodeRecord, QualityFlag, MetricType

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

logger = logging.getLogger(__name__)


def main():
    """
    Pipeline principal del sistema GeoDemographics One.

    Fase 1: Ingesta y Normalización Geoespacial para España
    """
    logger.info("=" * 80)
    logger.info("GeoDemographics One - Pipeline de Ingesta de Datos")
    logger.info("=" * 80)

    # ========================================================================
    # PASO 1: Inicializar componentes
    # ========================================================================

    logger.info("\n📦 PASO 1: Inicializando componentes...")

    data_manager = DataManager(output_dir=Path("data/processed"))
    spatial_interpolator = SpatialInterpolator(crs_for_area="EPSG:3857")
    coast_enricher = CoastEnricher(crs_for_distance="EPSG:3857", beach_threshold_km=1.0)

    year = 2023

    # ========================================================================
    # PASO 2: Cargar geometrías (Códigos Postales, Secciones Censales, Costa)
    # ========================================================================

    logger.info("\n🗺️  PASO 2: Cargando geometrías...")

    # Conector para Códigos Postales
    geo_connector_cp = GeoConnector(geo_type="postal_codes")
    postal_codes_gdf = geo_connector_cp.get_data()

    if postal_codes_gdf is None or postal_codes_gdf.empty:
        logger.error("Error cargando códigos postales. Abortando.")
        return

    logger.info(f"✓ Códigos Postales cargados: {len(postal_codes_gdf)}")

    # Conector para Secciones Censales
    geo_connector_sec = GeoConnector(geo_type="census_sections")
    census_sections_gdf = geo_connector_sec.get_data()

    if census_sections_gdf is None or census_sections_gdf.empty:
        logger.error("Error cargando secciones censales. Abortando.")
        return

    logger.info(f"✓ Secciones Censales cargadas: {len(census_sections_gdf)}")

    # Conector para Línea de Costa
    geo_connector_coast = GeoConnector(geo_type="coastline")
    coastline_gdf = geo_connector_coast.get_data()

    if coastline_gdf is None or coastline_gdf.empty:
        logger.warning("⚠ Línea de costa no disponible. Se omitirá enriquecimiento costero.")
        coastline_gdf = None
    else:
        logger.info(f"✓ Línea de costa cargada")

    # ========================================================================
    # PASO 3: Cargar datos demográficos (INE Padrón)
    # ========================================================================

    logger.info("\n👥 PASO 3: Cargando datos de población (INE)...")

    ine_connector = INEPadronConnector(year=year)
    ine_data = ine_connector.get_data()

    if ine_data is None or ine_data.empty:
        logger.error("Error cargando datos del INE. Abortando.")
        return

    logger.info(f"✓ Datos INE cargados: {len(ine_data)} secciones censales")

    # ========================================================================
    # PASO 4: Join espacial - Añadir datos INE a geometrías de secciones
    # ========================================================================

    logger.info("\n🔗 PASO 4: Uniendo datos INE con geometrías censales...")

    # Merge datos con geometrías
    census_with_data = census_sections_gdf.merge(
        ine_data,
        on='seccion_censal',
        how='inner'
    )

    logger.info(
        f"✓ Join completado: {len(census_with_data)} secciones con datos de población"
    )

    # ========================================================================
    # PASO 5: Interpolación espacial - Secciones Censales -> Códigos Postales
    # ========================================================================

    logger.info("\n🎯 PASO 5: Interpolando población a Códigos Postales...")

    # Realizar interpolación areal
    population_interpolated = spatial_interpolator.interpolate_areal_weighting(
        source_gdf=census_with_data,
        target_gdf=postal_codes_gdf,
        value_columns=['population_total'],
        source_id_col='seccion_censal',
        target_id_col='postal_code'
    )

    if population_interpolated.empty:
        logger.error("Error en interpolación espacial. Abortando.")
        return

    logger.info(
        f"✓ Interpolación completada: {len(population_interpolated)} códigos postales con datos"
    )

    # ========================================================================
    # PASO 6: Enriquecimiento con información costera
    # ========================================================================

    if coastline_gdf is not None:
        logger.info("\n🏖️  PASO 6: Calculando distancias a la costa...")

        coastal_data = coast_enricher.enrich_with_coastal_data(
            target_gdf=postal_codes_gdf,
            coastline_gdf=coastline_gdf,
            id_col='postal_code'
        )

        logger.info(
            f"✓ Datos costeros calculados para {len(coastal_data)} códigos postales"
        )
    else:
        logger.info("\n⏭️  PASO 6: Omitido (sin datos de línea de costa)")
        coastal_data = None

    # ========================================================================
    # PASO 7: Cargar datos climáticos (AEMET)
    # ========================================================================

    logger.info("\n🌡️  PASO 7: Cargando datos climáticos (AEMET)...")

    aemet_connector = AEMETConnector(year=year)
    aemet_data = aemet_connector.get_data()

    if aemet_data is None or aemet_data.empty:
        logger.warning("⚠ Datos climáticos no disponibles")
        aemet_data = None
    else:
        logger.info(f"✓ Datos AEMET cargados: {len(aemet_data)} estaciones")

        # Crear GeoDataFrame desde estaciones AEMET
        aemet_gdf = gpd.GeoDataFrame(
            aemet_data,
            geometry=gpd.points_from_xy(aemet_data['lon'], aemet_data['lat']),
            crs="EPSG:4326"
        )

        # Interpolar temperatura a códigos postales usando IDW
        logger.info("Interpolando temperaturas a Códigos Postales (IDW)...")

        temp_interpolated = spatial_interpolator.interpolate_distance_weighting(
            source_gdf=aemet_gdf,
            target_gdf=postal_codes_gdf,
            value_columns=['temperature_avg'],
            source_id_col='station_id',
            target_id_col='postal_code',
            k_nearest=3,
            power=2.0
        )

        logger.info(
            f"✓ Temperaturas interpoladas para {len(temp_interpolated)} códigos postales"
        )

    # ========================================================================
    # PASO 8: Consolidar todos los datos por Código Postal
    # ========================================================================

    logger.info("\n🔄 PASO 8: Consolidando datos por Código Postal...")

    # Empezar con población interpolada
    consolidated = population_interpolated.copy()

    # Añadir datos costeros si existen
    if coastal_data is not None:
        consolidated = consolidated.merge(
            coastal_data,
            on='postal_code',
            how='left'
        )

    # Añadir temperatura si existe
    if aemet_data is not None:
        consolidated = consolidated.merge(
            temp_interpolated,
            on='postal_code',
            how='left'
        )

    logger.info(f"✓ Datos consolidados: {len(consolidated)} códigos postales")
    logger.info(f"  Columnas: {list(consolidated.columns)}")

    # ========================================================================
    # PASO 9: Normalizar al esquema estándar (PostalCodeRecord)
    # ========================================================================

    logger.info("\n📋 PASO 9: Normalizando al esquema estándar...")

    normalized_records = []

    for _, row in consolidated.iterrows():
        postal_code = row['postal_code']

        # Registro de población
        if pd.notna(row.get('population_total_interpolated')):
            pop_record = PostalCodeRecord(
                postal_code=postal_code,
                metric_key=MetricType.POPULATION_TOTAL,
                metric_value=float(row['population_total_interpolated']),
                year=year,
                source_tag='INE',
                quality_flag=QualityFlag.ESTIMATED,  # Porque fue interpolado
                country_code='ES',
                metadata={'interpolation_method': 'areal_weighting'}
            )
            normalized_records.append(pop_record.to_dict())

        # Registro de distancia a costa
        if coastal_data is not None and pd.notna(row.get('distance_to_coast_km')):
            coast_dist_record = PostalCodeRecord(
                postal_code=postal_code,
                metric_key=MetricType.DISTANCE_TO_COAST_KM,
                metric_value=float(row['distance_to_coast_km']),
                year=year,
                source_tag='GEO_COASTLINE',
                quality_flag=QualityFlag.EXACT,
                country_code='ES',
                metadata={
                    'is_beach_area': bool(row.get('is_beach_area', False)),
                    'coastal_quadrant': row.get('coastal_quadrant', 'UNKNOWN')
                }
            )
            normalized_records.append(coast_dist_record.to_dict())

        # Registro de temperatura
        if aemet_data is not None and pd.notna(row.get('temperature_avg_interpolated')):
            temp_record = PostalCodeRecord(
                postal_code=postal_code,
                metric_key=MetricType.TEMPERATURE_AVG,
                metric_value=float(row['temperature_avg_interpolated']),
                year=year,
                source_tag='AEMET',
                quality_flag=QualityFlag.ESTIMATED,  # IDW interpolation
                country_code='ES',
                metadata={'interpolation_method': 'idw', 'k_nearest': 3}
            )
            normalized_records.append(temp_record.to_dict())

    normalized_df = pd.DataFrame(normalized_records)

    logger.info(f"✓ Normalizados {len(normalized_df)} registros al esquema estándar")

    # ========================================================================
    # PASO 10: Guardar resultados en Parquet particionado
    # ========================================================================

    logger.info("\n💾 PASO 10: Guardando resultados en Parquet...")

    try:
        output_path = data_manager.save_to_parquet(
            df=normalized_df,
            dataset_name="postal_code_data",
            partition_cols=['year', 'source_tag']
        )

        logger.info(f"✓ Datos guardados en: {output_path}")

    except Exception as e:
        logger.error(f"✗ Error guardando datos: {str(e)}")
        return

    # ========================================================================
    # PASO 11: Generar resumen y estadísticas
    # ========================================================================

    logger.info("\n📊 PASO 11: Generando resumen...")

    logger.info("\n" + "=" * 80)
    logger.info("RESUMEN DE EJECUCIÓN")
    logger.info("=" * 80)

    logger.info(f"\n✓ Pipeline completado exitosamente")
    logger.info(f"  - Año procesado: {year}")
    logger.info(f"  - Códigos Postales: {normalized_df['postal_code'].nunique()}")
    logger.info(f"  - Registros totales: {len(normalized_df)}")
    logger.info(f"  - Fuentes de datos: {normalized_df['source_tag'].unique().tolist()}")
    logger.info(f"  - Métricas disponibles: {normalized_df['metric_key'].unique().tolist()}")

    # Estadísticas por métrica
    logger.info("\n📈 Estadísticas por métrica:")
    for metric in normalized_df['metric_key'].unique():
        metric_data = normalized_df[normalized_df['metric_key'] == metric]['metric_value']
        logger.info(
            f"  - {metric}:\n"
            f"      Min: {metric_data.min():.2f}\n"
            f"      Max: {metric_data.max():.2f}\n"
            f"      Media: {metric_data.mean():.2f}\n"
            f"      Registros: {len(metric_data)}"
        )

    # Ejemplo de cómo cargar datos
    logger.info("\n" + "=" * 80)
    logger.info("EJEMPLO DE USO")
    logger.info("=" * 80)
    logger.info("\nPara cargar los datos guardados:")
    logger.info("```python")
    logger.info("from src.core import DataManager")
    logger.info("dm = DataManager()")
    logger.info("")
    logger.info("# Cargar solo datos del INE del 2023")
    logger.info("df = dm.load_from_parquet(")
    logger.info("    filters=[('year', '=', 2023), ('source_tag', '=', 'INE')]")
    logger.info(")")
    logger.info("```")

    logger.info("\n" + "=" * 80)
    logger.info("✅ Pipeline finalizado")
    logger.info("=" * 80)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("\n⚠ Ejecución interrumpida por el usuario")
    except Exception as e:
        logger.error(f"\n✗ Error fatal: {str(e)}", exc_info=True)
        exit(1)
