"""
Spatial Interpolator - Motor de interpolación geoespacial

Este es el componente CRÍTICO del sistema que resuelve el problema fundamental:
Convertir datos de Secciones Censales (unidades administrativas) a Códigos Postales
(unidades logísticas) cuando sus geometrías NO coinciden.

Método: Areal Weighting Interpolation (Interpolación Ponderada por Área)

Principio:
Si una Sección Censal con 1000 habitantes se solapa con 3 Códigos Postales,
y el CP1 contiene el 50% del área, CP2 el 30% y CP3 el 20%,
entonces asignamos: CP1=500, CP2=300, CP3=200 habitantes.

Asunciones:
1. Distribución homogénea: La población/métrica se distribuye uniformemente en el área.
   (No es perfecta, pero es la mejor aproximación sin datos más granulares)
2. Aditividad: Las métricas son sumables (población sí, temperatura NO)
"""

import logging
from typing import Optional, List, Dict, Tuple
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point
import numpy as np

logger = logging.getLogger(__name__)


class SpatialInterpolator:
    """
    Motor de interpolación espacial mediante areal weighting.

    Este motor realiza la transformación geoespacial core del sistema:
    source_geometry (ej: Secciones Censales) -> target_geometry (ej: Códigos Postales)

    Soporta dos estrategias:
    1. Areal Weighting: Para métricas extensivas (población, viviendas)
    2. Distance Weighting: Para métricas intensivas (temperatura, renta media)
    """

    def __init__(self, crs_for_area: str = "EPSG:3857"):
        """
        Inicializa el interpolador espacial.

        Args:
            crs_for_area: CRS para calcular áreas (debe ser proyección métrica).
                         EPSG:3857 (Web Mercator) es una buena aproximación global.
                         Para España, EPSG:25830 (UTM 30N) es más preciso.
        """
        self.crs_for_area = crs_for_area
        self.logger = logging.getLogger(__name__)

    def interpolate_areal_weighting(
        self,
        source_gdf: gpd.GeoDataFrame,
        target_gdf: gpd.GeoDataFrame,
        value_columns: List[str],
        source_id_col: str,
        target_id_col: str
    ) -> pd.DataFrame:
        """
        Interpola valores de source a target usando areal weighting.

        Algoritmo:
        1. Calcular intersecciones entre source y target geometrías
        2. Para cada intersección, calcular:
           weight = area_interseccion / area_source
        3. Distribuir valor: value_distribuido = value_source * weight
        4. Agregar (sumar) todos los valores distribuidos por target

        Args:
            source_gdf: GeoDataFrame con geometrías origen (ej: Secciones Censales)
            target_gdf: GeoDataFrame con geometrías destino (ej: Códigos Postales)
            value_columns: Lista de columnas numéricas a interpolar
            source_id_col: Nombre de columna ID en source_gdf
            target_id_col: Nombre de columna ID en target_gdf

        Returns:
            DataFrame con valores interpolados:
            - {target_id_col}: ID del target
            - {value_col}_interpolated: Valor interpolado para cada columna

        Raises:
            ValueError: Si las columnas especificadas no existen o CRS no coincide
        """
        self.logger.info(
            f"Iniciando interpolación areal: "
            f"{len(source_gdf)} sources -> {len(target_gdf)} targets"
        )

        # Validaciones
        self._validate_inputs(
            source_gdf, target_gdf, value_columns,
            source_id_col, target_id_col
        )

        # Reproyectar a CRS métrico para calcular áreas correctamente
        source_projected = source_gdf.to_crs(self.crs_for_area)
        target_projected = target_gdf.to_crs(self.crs_for_area)

        # Calcular áreas de geometrías source
        source_projected['_source_area'] = source_projected.geometry.area

        # Eliminar geometrías con área cero
        valid_sources = source_projected['_source_area'] > 0
        if not valid_sources.all():
            removed = (~valid_sources).sum()
            self.logger.warning(
                f"Eliminadas {removed} geometrías source con área cero"
            )
            source_projected = source_projected[valid_sources].copy()

        self.logger.info("Calculando intersecciones espaciales...")

        # Realizar spatial join para encontrar solapamientos
        # 'intersects' es más rápido que calcular intersección directa
        intersections = gpd.sjoin(
            target_projected,
            source_projected,
            how='inner',
            predicate='intersects'
        )

        self.logger.info(
            f"Encontradas {len(intersections)} intersecciones potenciales"
        )

        if intersections.empty:
            self.logger.warning(
                "⚠ No se encontraron intersecciones entre source y target. "
                "Verifica que las geometrías se solapen espacialmente."
            )
            # Retornar DataFrame vacío con estructura correcta
            result_cols = [target_id_col] + [f"{col}_interpolated" for col in value_columns]
            return pd.DataFrame(columns=result_cols)

        # Calcular intersecciones reales y sus áreas
        self.logger.info("Calculando áreas de intersección...")

        intersection_data = []

        for idx, row in intersections.iterrows():
            try:
                # Obtener geometrías
                target_geom = row['geometry']  # geometry del target (left)
                source_idx = row['index_right']  # índice del source
                source_row = source_projected.loc[source_idx]
                source_geom = source_row['geometry']

                # Calcular intersección real
                intersection_geom = target_geom.intersection(source_geom)

                if intersection_geom.is_empty:
                    continue

                # Calcular área de intersección
                intersection_area = intersection_geom.area

                if intersection_area <= 0:
                    continue

                # Calcular peso (weight)
                source_area = source_row['_source_area']
                weight = intersection_area / source_area

                # Guardar datos de intersección
                intersection_record = {
                    target_id_col: row[target_id_col],
                    source_id_col: source_row[source_id_col],
                    'weight': weight,
                    'intersection_area': intersection_area,
                    'source_area': source_area
                }

                # Distribuir valores según peso
                for col in value_columns:
                    source_value = source_row[col]
                    distributed_value = source_value * weight
                    intersection_record[f"{col}_distributed"] = distributed_value

                intersection_data.append(intersection_record)

            except Exception as e:
                self.logger.warning(
                    f"Error procesando intersección {idx}: {str(e)}"
                )
                continue

        if not intersection_data:
            self.logger.warning("No se calcularon intersecciones válidas")
            result_cols = [target_id_col] + [f"{col}_interpolated" for col in value_columns]
            return pd.DataFrame(columns=result_cols)

        # Crear DataFrame con intersecciones
        intersections_df = pd.DataFrame(intersection_data)

        self.logger.info(
            f"Calculadas {len(intersections_df)} intersecciones válidas"
        )

        # Agregar (sumar) valores distribuidos por target
        self.logger.info("Agregando valores por target...")

        aggregation_dict = {
            f"{col}_distributed": 'sum'
            for col in value_columns
        }

        result_df = intersections_df.groupby(target_id_col).agg(
            aggregation_dict
        ).reset_index()

        # Renombrar columnas
        rename_dict = {
            f"{col}_distributed": f"{col}_interpolated"
            for col in value_columns
        }
        result_df = result_df.rename(columns=rename_dict)

        # Estadísticas de interpolación
        total_targets_covered = len(result_df)
        coverage_pct = (total_targets_covered / len(target_gdf)) * 100

        self.logger.info(
            f"✓ Interpolación completada:\n"
            f"  - Targets con datos: {total_targets_covered}/{len(target_gdf)} ({coverage_pct:.1f}%)\n"
            f"  - Valores interpolados: {value_columns}"
        )

        return result_df

    def interpolate_distance_weighting(
        self,
        source_gdf: gpd.GeoDataFrame,
        target_gdf: gpd.GeoDataFrame,
        value_columns: List[str],
        source_id_col: str,
        target_id_col: str,
        k_nearest: int = 3,
        power: float = 2.0
    ) -> pd.DataFrame:
        """
        Interpola valores usando Inverse Distance Weighting (IDW).

        Este método es apropiado para métricas intensivas (temperatura, precio medio)
        donde los valores no son aditivos sino que varían espacialmente.

        Algoritmo:
        1. Para cada target, encontrar k sources más cercanas
        2. Calcular distancias
        3. Calcular pesos: w_i = 1 / (distance_i ^ power)
        4. Interpolar: value = sum(w_i * value_i) / sum(w_i)

        Args:
            source_gdf: GeoDataFrame con puntos/polígonos origen
            target_gdf: GeoDataFrame con puntos/polígonos destino
            value_columns: Columnas a interpolar
            source_id_col: ID de source
            target_id_col: ID de target
            k_nearest: Número de vecinos más cercanos a considerar
            power: Exponente de distancia (default=2, IDW cuadrático)

        Returns:
            DataFrame con valores interpolados usando IDW
        """
        self.logger.info(
            f"Iniciando interpolación IDW (k={k_nearest}, p={power}): "
            f"{len(source_gdf)} sources -> {len(target_gdf)} targets"
        )

        # Validaciones
        self._validate_inputs(
            source_gdf, target_gdf, value_columns,
            source_id_col, target_id_col
        )

        # Reproyectar a CRS métrico
        source_projected = source_gdf.to_crs(self.crs_for_area)
        target_projected = target_gdf.to_crs(self.crs_for_area)

        # Calcular centroides (para uniformizar cálculo de distancias)
        source_centroids = source_projected.geometry.centroid
        target_centroids = target_projected.geometry.centroid

        results = []

        for target_idx, target_row in target_projected.iterrows():
            target_point = target_centroids.loc[target_idx]
            target_id = target_row[target_id_col]

            # Calcular distancias a todos los sources
            distances = source_centroids.distance(target_point)

            # Encontrar k más cercanos
            k_nearest_indices = distances.nsmallest(k_nearest).index

            # Calcular pesos IDW
            k_distances = distances.loc[k_nearest_indices]

            # Evitar división por cero (si distancia es 0, usar valor directo)
            if (k_distances == 0).any():
                # Hay un source exactamente en la ubicación del target
                exact_match_idx = k_distances.idxmin()
                result_record = {target_id_col: target_id}

                for col in value_columns:
                    result_record[f"{col}_interpolated"] = (
                        source_projected.loc[exact_match_idx, col]
                    )

                results.append(result_record)
                continue

            # Calcular pesos: w = 1 / d^p
            weights = 1 / (k_distances ** power)
            weights_normalized = weights / weights.sum()

            # Interpolar valores
            result_record = {target_id_col: target_id}

            for col in value_columns:
                k_values = source_projected.loc[k_nearest_indices, col]
                interpolated_value = (k_values * weights_normalized).sum()
                result_record[f"{col}_interpolated"] = interpolated_value

            results.append(result_record)

        result_df = pd.DataFrame(results)

        self.logger.info(
            f"✓ Interpolación IDW completada: {len(result_df)} targets procesados"
        )

        return result_df

    def _validate_inputs(
        self,
        source_gdf: gpd.GeoDataFrame,
        target_gdf: gpd.GeoDataFrame,
        value_columns: List[str],
        source_id_col: str,
        target_id_col: str
    ):
        """
        Valida inputs del interpolador.

        Raises:
            ValueError: Si hay problemas con los inputs
        """
        # Validar que son GeoDataFrames
        if not isinstance(source_gdf, gpd.GeoDataFrame):
            raise ValueError("source_gdf debe ser un GeoDataFrame")

        if not isinstance(target_gdf, gpd.GeoDataFrame):
            raise ValueError("target_gdf debe ser un GeoDataFrame")

        # Validar que no están vacíos
        if source_gdf.empty:
            raise ValueError("source_gdf está vacío")

        if target_gdf.empty:
            raise ValueError("target_gdf está vacío")

        # Validar CRS
        if source_gdf.crs is None:
            raise ValueError("source_gdf no tiene CRS definido")

        if target_gdf.crs is None:
            raise ValueError("target_gdf no tiene CRS definido")

        # CRS deben ser iguales (o se reproyectan automáticamente)
        if source_gdf.crs != target_gdf.crs:
            self.logger.warning(
                f"CRS diferentes: source={source_gdf.crs}, target={target_gdf.crs}. "
                "Se reproyectará automáticamente."
            )

        # Validar columnas de ID
        if source_id_col not in source_gdf.columns:
            raise ValueError(
                f"Columna '{source_id_col}' no encontrada en source_gdf. "
                f"Disponibles: {list(source_gdf.columns)}"
            )

        if target_id_col not in target_gdf.columns:
            raise ValueError(
                f"Columna '{target_id_col}' no encontrada en target_gdf. "
                f"Disponibles: {list(target_gdf.columns)}"
            )

        # Validar columnas de valores
        missing_cols = set(value_columns) - set(source_gdf.columns)
        if missing_cols:
            raise ValueError(
                f"Columnas faltantes en source_gdf: {missing_cols}. "
                f"Disponibles: {list(source_gdf.columns)}"
            )

        # Validar que son numéricas
        for col in value_columns:
            if not pd.api.types.is_numeric_dtype(source_gdf[col]):
                raise ValueError(
                    f"Columna '{col}' debe ser numérica, tipo actual: {source_gdf[col].dtype}"
                )
