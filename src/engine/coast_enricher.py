"""
Coast Enricher - Enriquecimiento con información de proximidad al mar

Este módulo añade métricas de proximidad a la costa para cada código postal.
Es relevante para análisis de turismo, precios inmobiliarios, riesgo climático, etc.

Métricas calculadas:
1. distance_to_coast_km: Distancia mínima del centroide del CP a la línea de costa
2. is_beach_area: Boolean indicando si el CP está en zona costera (<1km)
3. coastal_orientation: Orientación geográfica de la costa más cercana (N, S, E, W)
"""

import logging
from typing import Optional, Tuple
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point, LineString, MultiLineString
import numpy as np

logger = logging.getLogger(__name__)


class CoastEnricher:
    """
    Motor de enriquecimiento con información costera.

    Calcula distancias y características relacionadas con la proximidad al mar
    para cada código postal o punto de interés.
    """

    def __init__(
        self,
        crs_for_distance: str = "EPSG:3857",
        beach_threshold_km: float = 1.0
    ):
        """
        Inicializa el enricher de costa.

        Args:
            crs_for_distance: CRS métrico para calcular distancias precisas
                             EPSG:3857 (Web Mercator) es buena aproximación
                             EPSG:25830 (UTM 30N) mejor para España
            beach_threshold_km: Distancia en km para considerar "zona de playa"
        """
        self.crs_for_distance = crs_for_distance
        self.beach_threshold_km = beach_threshold_km
        self.logger = logging.getLogger(__name__)

    def enrich_with_coastal_data(
        self,
        target_gdf: gpd.GeoDataFrame,
        coastline_gdf: gpd.GeoDataFrame,
        id_col: str = 'postal_code'
    ) -> pd.DataFrame:
        """
        Enriquece geometrías con información de proximidad a la costa.

        Algoritmo:
        1. Calcular centroide de cada target geometry
        2. Para cada centroide, calcular distancia mínima a la línea de costa
        3. Determinar si está en "zona de playa" según threshold
        4. Calcular orientación de la costa más cercana (opcional)

        Args:
            target_gdf: GeoDataFrame con geometrías a enriquecer (ej: Códigos Postales)
            coastline_gdf: GeoDataFrame con línea(s) de costa
            id_col: Nombre de columna identificadora en target_gdf

        Returns:
            DataFrame con métricas costeras:
            - {id_col}: Identificador
            - distance_to_coast_km: Distancia a costa en kilómetros
            - is_beach_area: Boolean (True si < threshold)
            - coastal_quadrant: Cuadrante geográfico ('N', 'S', 'E', 'W', 'INLAND')

        Raises:
            ValueError: Si inputs son inválidos
        """
        self.logger.info(
            f"Iniciando enriquecimiento costero para {len(target_gdf)} geometrías"
        )

        # Validaciones
        self._validate_inputs(target_gdf, coastline_gdf, id_col)

        # Reproyectar a CRS métrico para distancias precisas
        target_projected = target_gdf.to_crs(self.crs_for_distance)
        coastline_projected = coastline_gdf.to_crs(self.crs_for_distance)

        # Unificar líneas de costa en una sola geometría
        # Si hay múltiples LineStrings, combinarlas
        if len(coastline_projected) > 1:
            self.logger.info("Unificando múltiples líneas de costa...")
            from shapely.ops import linemerge, unary_union
            unified_coastline = unary_union(coastline_projected.geometry)
        else:
            unified_coastline = coastline_projected.geometry.iloc[0]

        self.logger.info("Calculando centroides de geometrías...")
        target_centroids = target_projected.geometry.centroid

        results = []

        self.logger.info("Calculando distancias a la costa...")

        for idx, centroid in target_centroids.items():
            target_id = target_projected.loc[idx, id_col]

            try:
                # Calcular distancia mínima a la costa (en metros)
                distance_m = centroid.distance(unified_coastline)

                # Convertir a kilómetros
                distance_km = distance_m / 1000.0

                # Determinar si es zona de playa
                is_beach = distance_km < self.beach_threshold_km

                # Determinar orientación costera (cuadrante)
                quadrant = self._get_coastal_quadrant(
                    centroid,
                    unified_coastline,
                    distance_km
                )

                results.append({
                    id_col: target_id,
                    'distance_to_coast_km': round(distance_km, 2),
                    'is_beach_area': is_beach,
                    'coastal_quadrant': quadrant
                })

            except Exception as e:
                self.logger.warning(
                    f"Error calculando distancia para {target_id}: {str(e)}"
                )
                # Añadir valores por defecto
                results.append({
                    id_col: target_id,
                    'distance_to_coast_km': None,
                    'is_beach_area': False,
                    'coastal_quadrant': 'UNKNOWN'
                })

        result_df = pd.DataFrame(results)

        # Estadísticas
        beach_count = result_df['is_beach_area'].sum()
        beach_pct = (beach_count / len(result_df)) * 100

        avg_distance = result_df['distance_to_coast_km'].mean()

        self.logger.info(
            f"✓ Enriquecimiento costero completado:\n"
            f"  - Geometrías procesadas: {len(result_df)}\n"
            f"  - Zonas de playa (<{self.beach_threshold_km}km): {beach_count} ({beach_pct:.1f}%)\n"
            f"  - Distancia media a costa: {avg_distance:.1f} km"
        )

        return result_df

    def _get_coastal_quadrant(
        self,
        point: Point,
        coastline: LineString,
        distance_km: float
    ) -> str:
        """
        Determina el cuadrante geográfico de la costa más cercana.

        Útil para análisis (ej: "zonas del Mediterráneo" vs "Atlántico Norte")

        Args:
            point: Punto desde el cual calcular
            coastline: Línea de costa
            distance_km: Distancia precalculada a la costa

        Returns:
            Cuadrante: 'N', 'S', 'E', 'W', 'NE', 'NW', 'SE', 'SW', 'INLAND'
        """
        # Si está muy lejos (>100km), considerar interior
        if distance_km > 100:
            return 'INLAND'

        try:
            # Encontrar el punto más cercano en la línea de costa
            from shapely.ops import nearest_points
            _, nearest_point_on_coast = nearest_points(point, coastline)

            # Calcular vector desde point a nearest_point_on_coast
            dx = nearest_point_on_coast.x - point.x
            dy = nearest_point_on_coast.y - point.y

            # Calcular ángulo (en radianes)
            angle = np.arctan2(dy, dx)

            # Convertir a grados (0-360)
            angle_deg = np.degrees(angle) % 360

            # Determinar cuadrante basado en ángulo
            if 337.5 <= angle_deg or angle_deg < 22.5:
                return 'E'
            elif 22.5 <= angle_deg < 67.5:
                return 'NE'
            elif 67.5 <= angle_deg < 112.5:
                return 'N'
            elif 112.5 <= angle_deg < 157.5:
                return 'NW'
            elif 157.5 <= angle_deg < 202.5:
                return 'W'
            elif 202.5 <= angle_deg < 247.5:
                return 'SW'
            elif 247.5 <= angle_deg < 292.5:
                return 'S'
            else:  # 292.5 <= angle_deg < 337.5
                return 'SE'

        except Exception as e:
            self.logger.warning(f"Error determinando cuadrante: {str(e)}")
            return 'UNKNOWN'

    def calculate_coastal_exposure(
        self,
        target_gdf: gpd.GeoDataFrame,
        coastline_gdf: gpd.GeoDataFrame,
        id_col: str = 'postal_code',
        buffer_distance_km: float = 5.0
    ) -> pd.DataFrame:
        """
        Calcula "exposición costera" - qué porcentaje del CP está cerca del mar.

        Útil para análisis de riesgo climático (inundaciones, erosión).

        Args:
            target_gdf: GeoDataFrame con geometrías
            coastline_gdf: GeoDataFrame con línea de costa
            id_col: Columna ID
            buffer_distance_km: Distancia del buffer costero en km

        Returns:
            DataFrame con métricas de exposición:
            - {id_col}: Identificador
            - coastal_exposure_pct: % del área dentro del buffer costero
            - is_high_exposure: Boolean (True si >50% dentro del buffer)
        """
        self.logger.info(
            f"Calculando exposición costera (buffer={buffer_distance_km}km)..."
        )

        # Reproyectar
        target_projected = target_gdf.to_crs(self.crs_for_distance)
        coastline_projected = coastline_gdf.to_crs(self.crs_for_distance)

        # Crear buffer alrededor de la costa
        buffer_distance_m = buffer_distance_km * 1000
        coastal_buffer = coastline_projected.geometry.buffer(buffer_distance_m).unary_union

        results = []

        for idx, row in target_projected.iterrows():
            target_id = row[id_col]
            target_geom = row['geometry']

            try:
                # Calcular área total del target
                total_area = target_geom.area

                if total_area == 0:
                    results.append({
                        id_col: target_id,
                        'coastal_exposure_pct': 0.0,
                        'is_high_exposure': False
                    })
                    continue

                # Calcular área dentro del buffer costero
                intersection = target_geom.intersection(coastal_buffer)
                coastal_area = intersection.area if not intersection.is_empty else 0

                # Calcular porcentaje
                exposure_pct = (coastal_area / total_area) * 100

                results.append({
                    id_col: target_id,
                    'coastal_exposure_pct': round(exposure_pct, 2),
                    'is_high_exposure': exposure_pct > 50.0
                })

            except Exception as e:
                self.logger.warning(
                    f"Error calculando exposición para {target_id}: {str(e)}"
                )
                results.append({
                    id_col: target_id,
                    'coastal_exposure_pct': None,
                    'is_high_exposure': False
                })

        result_df = pd.DataFrame(results)

        high_exposure_count = result_df['is_high_exposure'].sum()

        self.logger.info(
            f"✓ Exposición costera calculada:\n"
            f"  - CPs con alta exposición (>50%): {high_exposure_count}"
        )

        return result_df

    def _validate_inputs(
        self,
        target_gdf: gpd.GeoDataFrame,
        coastline_gdf: gpd.GeoDataFrame,
        id_col: str
    ):
        """
        Valida inputs del enricher.

        Raises:
            ValueError: Si hay problemas con los inputs
        """
        if not isinstance(target_gdf, gpd.GeoDataFrame):
            raise ValueError("target_gdf debe ser un GeoDataFrame")

        if not isinstance(coastline_gdf, gpd.GeoDataFrame):
            raise ValueError("coastline_gdf debe ser un GeoDataFrame")

        if target_gdf.empty:
            raise ValueError("target_gdf está vacío")

        if coastline_gdf.empty:
            raise ValueError("coastline_gdf está vacío")

        if target_gdf.crs is None:
            raise ValueError("target_gdf no tiene CRS definido")

        if coastline_gdf.crs is None:
            raise ValueError("coastline_gdf no tiene CRS definido")

        if id_col not in target_gdf.columns:
            raise ValueError(
                f"Columna '{id_col}' no encontrada en target_gdf. "
                f"Disponibles: {list(target_gdf.columns)}"
            )

        # Validar que coastline tiene geometrías lineales
        valid_types = coastline_gdf.geometry.type.isin(
            ['LineString', 'MultiLineString']
        )

        if not valid_types.all():
            invalid_count = (~valid_types).sum()
            self.logger.warning(
                f"Advertencia: {invalid_count} geometrías de coastline no son lineales. "
                "Se intentará convertir automáticamente."
            )
