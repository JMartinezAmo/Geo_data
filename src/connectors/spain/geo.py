"""
Geo Connector - Conector para geometrías (Códigos Postales y Secciones Censales)

Este conector carga las geometrías necesarias para el proceso de interpolación espacial:
1. Códigos Postales: Polígonos de áreas de reparto postal
2. Secciones Censales: Polígonos de unidades administrativas del INE
3. Línea de Costa: Para calcular distancias al mar

Fuentes comunes:
- Cartografía del INE (secciones censales)
- Correos (códigos postales, no siempre público)
- OpenStreetMap / Nominatim
- CartoCiudad (IGN)
"""

import geopandas as gpd
import pandas as pd
from pathlib import Path
from typing import Optional, Literal
from shapely.geometry import Point, Polygon, MultiPolygon, LineString

from ...core.base_connector import BaseConnector


class GeoConnector(BaseConnector):
    """
    Conector para cargar geometrías geoespaciales.

    Soporta múltiples formatos:
    - Shapefile (.shp)
    - GeoJSON (.geojson)
    - GeoPackage (.gpkg)
    - PostGIS (TODO)
    """

    def __init__(
        self,
        geo_type: Literal["postal_codes", "census_sections", "coastline"],
        temp_dir: Path = Path("data/raw")
    ):
        """
        Inicializa el conector geoespacial.

        Args:
            geo_type: Tipo de geometría a cargar
            temp_dir: Directorio con archivos geoespaciales
        """
        super().__init__(
            name=f"Geo_{geo_type}",
            source_tag=f"GEO_{geo_type.upper()}",
            temp_dir=temp_dir
        )
        self.geo_type = geo_type

    def get_data(
        self,
        file_path: Optional[Path] = None,
        **kwargs
    ) -> Optional[gpd.GeoDataFrame]:
        """
        Carga geometrías desde archivo.

        Args:
            file_path: Path al archivo geoespacial (SHP, GeoJSON, GPKG)
            **kwargs: Parámetros adicionales para geopandas

        Returns:
            GeoDataFrame con geometrías cargadas
        """
        # Si no se proporciona path, buscar archivo por defecto
        if file_path is None:
            file_path = self._get_default_path()

        if file_path is None or not file_path.exists():
            self.logger.warning(
                f"Archivo geoespacial no encontrado para {self.geo_type}. "
                "Generando geometrías dummy..."
            )
            return self._create_dummy_geometries()

        return self.transform(file_path, **kwargs)

    def transform(self, raw_data_path: Path, **kwargs) -> gpd.GeoDataFrame:
        """
        Carga y normaliza geometrías.

        Args:
            raw_data_path: Path al archivo geoespacial
            **kwargs: Parámetros para geopandas.read_file()

        Returns:
            GeoDataFrame normalizado
        """
        try:
            self.logger.info(f"Cargando geometrías desde: {raw_data_path}")

            # Cargar geometrías con GeoPandas
            gdf = gpd.read_file(raw_data_path, **kwargs)

            self.logger.info(
                f"Geometrías cargadas: {len(gdf)} features, "
                f"CRS: {gdf.crs}, "
                f"tipo: {gdf.geometry.type.value_counts().to_dict()}"
            )

            # Validar CRS (Sistema de Referencia de Coordenadas)
            if gdf.crs is None:
                self.logger.warning(
                    "Geometrías sin CRS. Asumiendo EPSG:4326 (WGS84)"
                )
                gdf = gdf.set_crs("EPSG:4326")

            # Reproyectar a CRS estándar si es necesario
            # EPSG:4326 (WGS84) para compatibilidad global
            if gdf.crs.to_epsg() != 4326:
                self.logger.info(f"Reproyectando de {gdf.crs} a EPSG:4326")
                gdf = gdf.to_crs("EPSG:4326")

            # Validar geometrías
            invalid_geoms = ~gdf.geometry.is_valid
            if invalid_geoms.any():
                self.logger.warning(
                    f"Encontradas {invalid_geoms.sum()} geometrías inválidas. Corrigiendo..."
                )
                gdf.loc[invalid_geoms, 'geometry'] = (
                    gdf.loc[invalid_geoms, 'geometry'].buffer(0)
                )

            # Normalizar según tipo de geometría
            if self.geo_type == "postal_codes":
                gdf = self._normalize_postal_codes(gdf)
            elif self.geo_type == "census_sections":
                gdf = self._normalize_census_sections(gdf)
            elif self.geo_type == "coastline":
                gdf = self._normalize_coastline(gdf)

            self.logger.info(
                f"✓ Geometrías normalizadas: {len(gdf)} features válidas"
            )

            return gdf

        except Exception as e:
            self.logger.error(f"Error cargando geometrías: {str(e)}")
            raise

    def _normalize_postal_codes(self, gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """
        Normaliza GeoDataFrame de códigos postales.

        Busca columna con códigos postales y la estandariza.
        """
        # Buscar columna de código postal (nombres comunes)
        cp_col_names = ['cp', 'codigo_postal', 'postal_code', 'postcode', 'zipcode']
        cp_col = None

        for col in gdf.columns:
            if col.lower() in cp_col_names:
                cp_col = col
                break

        if cp_col is None:
            self.logger.warning(
                f"No se encontró columna de código postal. Columnas: {list(gdf.columns)}"
            )
            # Si no hay columna, crear IDs ficticios
            gdf['postal_code'] = [f"CP{i:05d}" for i in range(len(gdf))]
        else:
            # Normalizar códigos postales
            gdf['postal_code'] = gdf[cp_col].astype(str).str.strip().str.zfill(5)

        # Seleccionar columnas relevantes
        gdf = gdf[['postal_code', 'geometry']].copy()

        return gdf

    def _normalize_census_sections(self, gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """
        Normaliza GeoDataFrame de secciones censales.

        Busca columna con códigos de sección censal (CUSEC).
        """
        # Buscar columna de sección censal
        sec_col_names = ['cusec', 'seccion', 'censo', 'census_section', 'csection']
        sec_col = None

        for col in gdf.columns:
            if col.lower() in sec_col_names:
                sec_col = col
                break

        if sec_col is None:
            self.logger.warning(
                f"No se encontró columna de sección censal. Columnas: {list(gdf.columns)}"
            )
            gdf['seccion_censal'] = [f"SEC{i:05d}" for i in range(len(gdf))]
        else:
            gdf['seccion_censal'] = gdf[sec_col].astype(str).str.strip()

        # Seleccionar columnas relevantes
        gdf = gdf[['seccion_censal', 'geometry']].copy()

        return gdf

    def _normalize_coastline(self, gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """
        Normaliza GeoDataFrame de línea de costa.

        Convierte a LineString si es necesario.
        """
        # La línea de costa debe ser LineString o MultiLineString
        valid_types = gdf.geometry.type.isin(['LineString', 'MultiLineString'])

        if not valid_types.all():
            self.logger.warning(
                f"Geometrías no lineales encontradas. Convirtiendo bordes a líneas..."
            )
            # Convertir polígonos a sus bordes
            gdf.loc[~valid_types, 'geometry'] = (
                gdf.loc[~valid_types, 'geometry'].boundary
            )

        return gdf[['geometry']].copy()

    def _get_default_path(self) -> Optional[Path]:
        """
        Retorna path por defecto según tipo de geometría.

        Returns:
            Path esperado o None
        """
        default_paths = {
            "postal_codes": self.temp_dir / "spain_postal_codes.shp",
            "census_sections": self.temp_dir / "spain_census_sections.shp",
            "coastline": self.temp_dir / "spain_coastline.shp"
        }

        return default_paths.get(self.geo_type)

    def _create_dummy_geometries(self) -> gpd.GeoDataFrame:
        """
        Crea geometrías dummy para testing.

        Genera polígonos/líneas sintéticas distribuidas por España.
        Las geometrías se crean en una cuadrícula ordenada para asegurar
        solapamiento entre códigos postales y secciones censales.

        Returns:
            GeoDataFrame con geometrías sintéticas
        """
        import numpy as np
        from shapely.geometry import box

        self.logger.info(f"Generando geometrías dummy para {self.geo_type}...")

        if self.geo_type == "postal_codes":
            # Crear grid de códigos postales ficticios en Madrid
            # Área centrada en Madrid: lon ~-3.7, lat ~40.4
            # Crear grid de 5x5 = 25 códigos postales
            num_cols = 5
            num_rows = 5
            data = []

            center_lon = -3.7
            center_lat = 40.4
            cp_size = 0.1  # ~10km por lado

            for row in range(num_rows):
                for col in range(num_cols):
                    lon_min = center_lon + (col * cp_size) - (num_cols * cp_size / 2)
                    lat_min = center_lat + (row * cp_size) - (num_rows * cp_size / 2)

                    polygon = box(
                        lon_min,
                        lat_min,
                        lon_min + cp_size,
                        lat_min + cp_size
                    )

                    cp_index = row * num_cols + col
                    data.append({
                        'postal_code': f"{28000 + cp_index:05d}",
                        'geometry': polygon
                    })

            gdf = gpd.GeoDataFrame(data, crs="EPSG:4326")

        elif self.geo_type == "census_sections":
            # Crear secciones censales ficticias dentro del área de CPs
            # Cada CP tendrá 4 secciones (2x2 grid)
            # Total: 25 CPs * 4 secciones = 100 secciones
            num_cp_cols = 5
            num_cp_rows = 5
            sections_per_cp = 4  # 2x2 grid
            data = []

            center_lon = -3.7
            center_lat = 40.4
            cp_size = 0.1
            section_size = cp_size / 2  # Cada sección es 1/4 del CP

            section_id = 0
            for cp_row in range(num_cp_rows):
                for cp_col in range(num_cp_cols):
                    # Base del CP
                    cp_lon = center_lon + (cp_col * cp_size) - (num_cp_cols * cp_size / 2)
                    cp_lat = center_lat + (cp_row * cp_size) - (num_cp_rows * cp_size / 2)

                    # Crear 4 secciones dentro de este CP
                    for sec_row in range(2):
                        for sec_col in range(2):
                            lon_min = cp_lon + (sec_col * section_size)
                            lat_min = cp_lat + (sec_row * section_size)

                            polygon = box(
                                lon_min,
                                lat_min,
                                lon_min + section_size,
                                lat_min + section_size
                            )

                            data.append({
                                'seccion_censal': f"2807901{section_id:03d}",
                                'geometry': polygon
                            })

                            section_id += 1

            gdf = gpd.GeoDataFrame(data, crs="EPSG:4326")

        elif self.geo_type == "coastline":
            # Crear línea de costa simplificada de España
            # Perímetro aproximado de la península
            coast_coords = [
                (-9.0, 43.0),   # Galicia NO
                (-7.0, 43.5),   # Galicia N
                (-2.0, 43.5),   # País Vasco
                (3.0, 42.5),    # Cataluña
                (1.0, 38.0),    # Valencia
                (-1.0, 37.0),   # Murcia
                (-5.0, 36.0),   # Cádiz
                (-7.0, 37.5),   # Huelva
                (-9.0, 42.0),   # Portugal/Galicia
                (-9.0, 43.0),   # Cierre
            ]

            coastline = LineString(coast_coords)

            gdf = gpd.GeoDataFrame(
                [{'geometry': coastline}],
                crs="EPSG:4326"
            )

        else:
            raise ValueError(f"Tipo de geometría no soportado: {self.geo_type}")

        self.logger.info(
            f"✓ Geometrías dummy creadas: {len(gdf)} features"
        )

        return gdf
