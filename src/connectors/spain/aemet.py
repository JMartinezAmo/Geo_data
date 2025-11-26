"""
AEMET Connector - Conector para datos climáticos de AEMET

Agencia Estatal de Meteorología (AEMET) - Datos climáticos oficiales de España
API: https://opendata.aemet.es/

Proporciona:
- Temperaturas medias, máximas, mínimas
- Precipitación
- Horas de sol
- Datos históricos por estación meteorológica

Desafío: Los datos están por estación meteorológica (puntos geográficos),
necesitamos asignarlos a códigos postales mediante proximidad espacial.
"""

import pandas as pd
from pathlib import Path
from typing import Optional, Dict, Any

from ...core.base_connector import BaseConnector


class AEMETConnector(BaseConnector):
    """
    Conector para datos climáticos de AEMET.

    La API de AEMET requiere:
    1. Clave API (gratuita, solicitada en su web)
    2. Petición en dos pasos: solicitud -> obtener datos

    Este conector simplifica el proceso y normaliza los datos climáticos
    al formato estándar del sistema.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        year: int = 2023,
        temp_dir: Path = Path("data/raw")
    ):
        """
        Inicializa el conector AEMET.

        Args:
            api_key: Clave API de AEMET (obtener en opendata.aemet.es)
            year: Año de datos climáticos
            temp_dir: Directorio temporal
        """
        super().__init__(
            name=f"AEMET_{year}",
            source_tag="AEMET",
            temp_dir=temp_dir
        )
        self.api_key = api_key
        self.year = year
        self.base_url = "https://opendata.aemet.es/opendata/api"

    def get_data(
        self,
        csv_path: Optional[Path] = None,
        download: bool = False,
        **kwargs
    ) -> Optional[pd.DataFrame]:
        """
        Obtiene datos climáticos de AEMET.

        Args:
            csv_path: Path opcional a archivo CSV local con datos climáticos
            download: Si True, intenta descargar desde API (requiere api_key)
            **kwargs: Parámetros adicionales

        Returns:
            DataFrame con datos climáticos por estación
        """
        # Opción 1: Descargar desde API
        if download:
            if not self.api_key:
                self.logger.error(
                    "API key de AEMET requerida para descarga. "
                    "Obtén una en: https://opendata.aemet.es/centrodedescargas/altaUsuario"
                )
                return None

            return self._download_from_api()

        # Opción 2: Leer archivo local
        if csv_path is None:
            # Buscar archivo por defecto
            default_path = self.temp_dir / f"aemet_climate_{self.year}.csv"
            if not default_path.exists():
                self.logger.warning(
                    f"Archivo no encontrado: {default_path}. "
                    "Generando datos dummy..."
                )
                return self._create_dummy_data()

            csv_path = default_path

        if not csv_path.exists():
            self.logger.warning("Archivo AEMET no encontrado. Generando datos dummy...")
            return self._create_dummy_data()

        return self.transform(csv_path)

    def _download_from_api(self) -> Optional[pd.DataFrame]:
        """
        Descarga datos desde la API de AEMET.

        Proceso de la API:
        1. Hacer petición al endpoint deseado con API key
        2. Respuesta contiene URL temporal para descargar los datos
        3. Hacer segunda petición a esa URL para obtener JSON/CSV

        TODO: Implementar lógica completa de la API

        Returns:
            DataFrame con datos climáticos
        """
        self.logger.info("Descargando datos desde API de AEMET...")

        # TODO: Implementar peticiones a API
        # Ejemplo de endpoints:
        # - Valores climatológicos normales: /valores/climatologicos/normales/...
        # - Datos anuales: /valores/climatologicos/anuales/...

        # Pseudocódigo:
        # 1. headers = {'api_key': self.api_key}
        # 2. response = requests.get(f"{self.base_url}/endpoint", headers=headers)
        # 3. data_url = response.json()['datos']
        # 4. data_response = requests.get(data_url)
        # 5. data = data_response.json()
        # 6. df = pd.DataFrame(data)

        self.logger.warning("Descarga desde API no implementada aún. Usando datos dummy.")
        return self._create_dummy_data()

    def transform(self, raw_data_path: Path, **kwargs) -> pd.DataFrame:
        """
        Transforma datos crudos de AEMET al formato interno.

        Estructura esperada:
        - Código de estación (indicativo)
        - Latitud, Longitud (para asignar a CPs después)
        - Temperatura media anual
        - Precipitación total anual
        - Otros parámetros climáticos

        Args:
            raw_data_path: Path al archivo de datos AEMET
            **kwargs: Parámetros adicionales

        Returns:
            DataFrame normalizado con datos climáticos por estación
        """
        try:
            self.logger.info(f"Leyendo datos AEMET: {raw_data_path}")

            df = pd.read_csv(raw_data_path, encoding='utf-8')

            self.logger.info(
                f"Datos AEMET cargados: {len(df)} estaciones, "
                f"columnas: {list(df.columns)}"
            )

            # Normalizar nombres de columnas
            df.columns = df.columns.str.lower().str.strip()

            # TODO: Mapear columnas según formato real de AEMET
            # Ejemplo:
            # df = df.rename(columns={
            #     'indicativo': 'station_id',
            #     'latitud': 'lat',
            #     'longitud': 'lon',
            #     'tm_mes': 'temperature_avg',
            #     ...
            # })

            # Validar columnas esperadas
            expected_cols = ['station_id', 'lat', 'lon', 'temperature_avg']
            missing = set(expected_cols) - set(df.columns)

            if missing:
                self.logger.warning(
                    f"Columnas faltantes: {missing}. Usando datos dummy."
                )
                return self._create_dummy_data()

            # Limpieza
            df = df.dropna(subset=['station_id', 'temperature_avg'])

            # Validar rangos (temperaturas razonables para España: -10 a 40°C aprox)
            df = df[
                (df['temperature_avg'] >= -20) &
                (df['temperature_avg'] <= 50)
            ]

            # Añadir metadatos
            df['year'] = self.year
            df['source_tag'] = self.source_tag

            self.logger.info(
                f"✓ Transformación AEMET completada: {len(df)} estaciones válidas"
            )

            return df

        except Exception as e:
            self.logger.error(f"Error transformando datos AEMET: {str(e)}")
            raise

    def _create_dummy_data(self) -> pd.DataFrame:
        """
        Crea datos climáticos dummy para testing.

        Genera estaciones meteorológicas ficticias distribuidas por España
        con temperaturas medias realistas.

        Returns:
            DataFrame con datos climáticos sintéticos
        """
        import numpy as np

        self.logger.info("Generando datos climáticos dummy...")

        # Generar 50 estaciones distribuidas por España
        num_stations = 50

        # Rangos geográficos de España (aprox)
        # Latitud: 36°N (sur) a 43.5°N (norte)
        # Longitud: -9°W (oeste) a 3°E (este)

        data = []
        for i in range(num_stations):
            station_id = f"ES{i:04d}"

            # Coordenadas aleatorias en España peninsular
            lat = np.random.uniform(36.0, 43.5)
            lon = np.random.uniform(-9.0, 3.0)

            # Temperatura media anual: varía con latitud (más frío al norte)
            # Gradiente térmico: ~15°C en sur, ~12°C en norte
            base_temp = 18.0 - (lat - 36.0) * 0.8  # Gradiente latitudinal

            # Añadir variación aleatoria
            temperature_avg = base_temp + np.random.uniform(-2, 2)

            # Precipitación anual (mm): más en norte y oeste
            # Inverso de longitud (más precipitación al oeste)
            base_precip = 500 + (3.0 - lon) * 100

            precipitation_annual = max(
                200,
                base_precip + np.random.uniform(-200, 200)
            )

            data.append({
                'station_id': station_id,
                'lat': round(lat, 4),
                'lon': round(lon, 4),
                'temperature_avg': round(temperature_avg, 1),
                'temperature_max': round(temperature_avg + np.random.uniform(5, 10), 1),
                'temperature_min': round(temperature_avg - np.random.uniform(5, 10), 1),
                'precipitation_annual': round(precipitation_annual, 0),
                'year': self.year,
                'source_tag': self.source_tag
            })

        df = pd.DataFrame(data)

        self.logger.info(
            f"✓ Datos climáticos dummy creados: {len(df)} estaciones "
            f"(temp media: {df['temperature_avg'].mean():.1f}°C)"
        )

        return df
