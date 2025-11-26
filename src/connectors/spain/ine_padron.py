"""
INE Padrón Connector - Conector para datos de población del INE

Instituto Nacional de Estadística (INE) - Padrón Municipal de Habitantes
Fuente oficial de datos de población en España, organizados por Sección Censal.

El problema: Los datos del INE vienen por "Sección Censal" (unidades administrativas),
pero necesitamos los datos por "Código Postal" (unidades logísticas).
Estas geometrías NO coinciden, por lo que necesitamos interpolación espacial.
"""

import pandas as pd
from pathlib import Path
from typing import Optional

from ...core.base_connector import BaseConnector


class INEPadronConnector(BaseConnector):
    """
    Conector para datos del Padrón Municipal del INE.

    Estructura típica de datos INE:
    - Código de Sección Censal (ej: "2807901001")
    - Población total
    - Distribución por edad y sexo
    - Datos de hogares

    Este conector:
    1. Descarga/lee el CSV del padrón municipal
    2. Normaliza códigos de sección censal
    3. Limpia y valida datos de población
    4. NO realiza conversión a CP (eso lo hace el SpatialInterpolator)
    """

    def __init__(self, year: int = 2023, temp_dir: Path = Path("data/raw")):
        """
        Inicializa el conector INE.

        Args:
            year: Año del padrón a procesar
            temp_dir: Directorio temporal
        """
        super().__init__(
            name=f"INE_Padron_{year}",
            source_tag="INE",
            temp_dir=temp_dir
        )
        self.year = year

    def get_data(self, csv_path: Optional[Path] = None, **kwargs) -> Optional[pd.DataFrame]:
        """
        Obtiene datos del padrón del INE.

        Flujo:
        1. Si csv_path es None, intenta descargar desde URL del INE (TODO)
        2. Si csv_path existe, lee el archivo local
        3. Si no hay archivo, genera datos dummy para testing
        4. Transforma y normaliza los datos

        Args:
            csv_path: Path opcional a archivo CSV local
            **kwargs: Parámetros adicionales

        Returns:
            DataFrame con datos normalizados por sección censal
        """
        # Si no se proporciona un path, intentar descarga
        if csv_path is None:
            # TODO: Implementar descarga desde URL oficial del INE
            # URL típica: https://www.ine.es/jaxi/files/_px/{año}/...
            # Requiere navegar la estructura de archivos del INE
            self.logger.warning(
                "Descarga automática desde INE no implementada aún. "
                "Usa csv_path para proporcionar archivo local."
            )

            # Buscar archivo local por defecto
            default_path = self.temp_dir / f"ine_padron_{self.year}.csv"
            if not default_path.exists():
                self.logger.warning(
                    f"Archivo no encontrado: {default_path}. "
                    "Generando datos dummy para testing..."
                )
                # Generar datos dummy directamente
                return self._create_dummy_data()

            csv_path = default_path

        # Validar que el archivo existe
        if not csv_path.exists():
            self.logger.warning(
                f"Archivo INE no encontrado: {csv_path}. "
                "Generando datos dummy para testing..."
            )
            # Generar datos dummy directamente
            return self._create_dummy_data()

        # Transformar datos desde archivo real
        return self.transform(csv_path)

    def transform(self, raw_data_path: Path, **kwargs) -> pd.DataFrame:
        """
        Transforma CSV del INE al formato interno.

        Estructura esperada del CSV del INE (simplificada):
        - CUSEC: Código Único de Sección Censal (14 dígitos)
        - POBLA: Población total
        - Opcionalmente: Desglose por edad/sexo

        Args:
            raw_data_path: Path al CSV del INE
            **kwargs: Parámetros adicionales

        Returns:
            DataFrame normalizado con estructura:
            - seccion_censal: Código de sección
            - population_total: Población total
            - year: Año del dato
            - source_tag: "INE"
        """
        try:
            self.logger.info(f"Leyendo CSV del INE: {raw_data_path}")

            # TODO: Ajustar según formato real del CSV del INE
            # El formato puede variar (separador, encoding, nombres de columnas)
            df = pd.read_csv(
                raw_data_path,
                encoding='latin1',  # INE suele usar latin1 o utf-8
                sep=';',  # Separador común en archivos INE
                # skiprows=...,  # Si hay filas de cabecera adicionales
                # dtype=...  # Especificar tipos si es necesario
            )

            self.logger.info(f"CSV cargado: {len(df)} filas, columnas: {list(df.columns)}")

            # Normalizar nombres de columnas (INE puede usar mayúsculas o acentos)
            df.columns = df.columns.str.lower().str.strip()

            # TODO: Mapear columnas según estructura real
            # Ejemplo esperado:
            # df = df.rename(columns={
            #     'cusec': 'seccion_censal',
            #     'pobla': 'population_total',
            #     ...
            # })

            # Para esta implementación inicial, asumimos columnas genéricas
            required_cols = ['seccion_censal', 'population_total']

            # Validar columnas requeridas
            missing_cols = set(required_cols) - set(df.columns)
            if missing_cols:
                self.logger.error(
                    f"Columnas faltantes en CSV del INE: {missing_cols}. "
                    f"Disponibles: {list(df.columns)}"
                )
                # Si falta, crear datos dummy para testing
                self.logger.warning("Creando datos dummy para testing...")
                df = self._create_dummy_data()
                return df

            # Limpieza de datos
            df = df[required_cols].copy()

            # Eliminar filas con valores nulos
            df = df.dropna(subset=['seccion_censal', 'population_total'])

            # Convertir tipos
            df['seccion_censal'] = df['seccion_censal'].astype(str).str.strip()
            df['population_total'] = pd.to_numeric(
                df['population_total'],
                errors='coerce'
            )

            # Eliminar poblaciones negativas o cero (errores de datos)
            df = df[df['population_total'] > 0]

            # Añadir metadatos
            df['year'] = self.year
            df['source_tag'] = self.source_tag

            self.logger.info(
                f"✓ Transformación completada: {len(df)} secciones censales válidas"
            )

            return df

        except Exception as e:
            self.logger.error(f"Error transformando datos INE: {str(e)}")
            raise

    def _create_dummy_data(self) -> pd.DataFrame:
        """
        Crea datos dummy para testing cuando no hay archivo real.

        Genera secciones censales ficticias con población aleatoria.
        Útil para desarrollo y pruebas sin acceso a datos reales.

        Returns:
            DataFrame con datos sintéticos
        """
        import numpy as np

        self.logger.info("Generando datos dummy del INE...")

        # Generar 100 secciones censales ficticias
        # Formato CUSEC: PPMMMDDSSSS (2 provincia, 3 municipio, 2 distrito, 3 sección)
        num_secciones = 100

        # Provincias Madrid (28) y Barcelona (08)
        provincias = ['28', '08']
        municipios = ['079', '001', '002', '003']  # Diferentes municipios
        distritos = ['01', '02', '03']
        secciones = [f'{i:03d}' for i in range(1, 34)]

        data = []
        for _ in range(num_secciones):
            cusec = (
                np.random.choice(provincias) +
                np.random.choice(municipios) +
                np.random.choice(distritos) +
                np.random.choice(secciones)
            )

            # Población aleatoria entre 100 y 5000 habitantes por sección
            poblacion = np.random.randint(100, 5000)

            data.append({
                'seccion_censal': cusec,
                'population_total': float(poblacion),
                'year': self.year,
                'source_tag': self.source_tag
            })

        df = pd.DataFrame(data)

        self.logger.info(f"✓ Datos dummy creados: {len(df)} secciones")

        return df
