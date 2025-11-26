"""
DataManager - Orquestador de conectores y gestión de almacenamiento

Este módulo coordina la ejecución de múltiples conectores y gestiona el
almacenamiento eficiente de datos en formato Parquet particionado.
"""

import logging
from pathlib import Path
from typing import List, Optional, Dict, Any
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from datetime import datetime

from .base_connector import BaseConnector

logger = logging.getLogger(__name__)


class DataManager:
    """
    Orquestador central del sistema de ingesta de datos.

    Responsabilidades:
    - Ejecutar múltiples conectores en secuencia
    - Agregar resultados de diferentes fuentes
    - Guardar datos en Parquet particionado por año/fuente
    - Gestionar metadatos de ejecución

    El particionado por año y source_tag permite:
    1. Lecturas eficientes de subconjuntos de datos
    2. Actualizaciones incrementales sin reescribir todo
    3. Escalabilidad a múltiples países/fuentes
    """

    def __init__(self, output_dir: Path = Path("data/processed")):
        """
        Inicializa el DataManager.

        Args:
            output_dir: Directorio raíz para almacenar datos procesados
        """
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(__name__)
        self.execution_log: List[Dict[str, Any]] = []

    def run_connectors(
        self,
        connectors: List[BaseConnector],
        fail_fast: bool = False
    ) -> pd.DataFrame:
        """
        Ejecuta múltiples conectores y agrega sus resultados.

        Args:
            connectors: Lista de conectores a ejecutar
            fail_fast: Si True, detiene la ejecución al primer fallo.
                      Si False (default), continúa ejecutando otros conectores.

        Returns:
            DataFrame consolidado con datos de todas las fuentes

        Raises:
            RuntimeError: Solo si fail_fast=True y un conector falla
        """
        all_data: List[pd.DataFrame] = []
        self.logger.info(f"🚀 Iniciando ejecución de {len(connectors)} conectores")

        for connector in connectors:
            start_time = datetime.now()

            try:
                df = connector.execute()

                execution_time = (datetime.now() - start_time).total_seconds()

                if df is not None and not df.empty:
                    all_data.append(df)
                    self.logger.info(
                        f"✓ {connector.name}: {len(df)} registros "
                        f"({execution_time:.2f}s)"
                    )

                    # Registrar ejecución exitosa
                    self.execution_log.append({
                        "connector": connector.name,
                        "status": "success",
                        "records": len(df),
                        "execution_time": execution_time,
                        "timestamp": datetime.now().isoformat()
                    })
                else:
                    self.logger.warning(
                        f"⚠ {connector.name}: Sin datos "
                        f"({execution_time:.2f}s)"
                    )

                    self.execution_log.append({
                        "connector": connector.name,
                        "status": "no_data",
                        "records": 0,
                        "execution_time": execution_time,
                        "timestamp": datetime.now().isoformat()
                    })

            except Exception as e:
                execution_time = (datetime.now() - start_time).total_seconds()

                self.logger.error(
                    f"✗ {connector.name}: Error - {str(e)} "
                    f"({execution_time:.2f}s)"
                )

                self.execution_log.append({
                    "connector": connector.name,
                    "status": "error",
                    "error": str(e),
                    "execution_time": execution_time,
                    "timestamp": datetime.now().isoformat()
                })

                if fail_fast:
                    raise RuntimeError(
                        f"Ejecución detenida por error en {connector.name}: {e}"
                    )

        # Consolidar todos los DataFrames
        if not all_data:
            self.logger.warning("⚠ Ningún conector retornó datos")
            return pd.DataFrame()

        combined_df = pd.concat(all_data, ignore_index=True)
        self.logger.info(
            f"✓ Consolidación completa: {len(combined_df)} registros totales"
        )

        return combined_df

    def save_to_parquet(
        self,
        df: pd.DataFrame,
        dataset_name: str = "postal_code_data",
        partition_cols: Optional[List[str]] = None
    ) -> Path:
        """
        Guarda DataFrame en formato Parquet particionado.

        Estrategia de particionado:
        - Por defecto particiona por ['year', 'source_tag']
        - Permite consultas eficientes: "dame datos de 2023 del INE"
        - Compatible con sistemas distribuidos (Spark, Dask, Arrow)

        Args:
            df: DataFrame a guardar
            dataset_name: Nombre del dataset (subdirectorio)
            partition_cols: Columnas para particionar (default: ['year', 'source_tag'])

        Returns:
            Path al directorio del dataset creado

        Raises:
            ValueError: Si el DataFrame está vacío o faltan columnas de partición
        """
        if df.empty:
            raise ValueError("No se puede guardar un DataFrame vacío")

        if partition_cols is None:
            partition_cols = ['year', 'source_tag']

        # Validar que existen las columnas de partición
        missing_cols = set(partition_cols) - set(df.columns)
        if missing_cols:
            raise ValueError(
                f"Columnas de partición faltantes: {missing_cols}. "
                f"Disponibles: {list(df.columns)}"
            )

        dataset_path = self.output_dir / dataset_name
        dataset_path.mkdir(parents=True, exist_ok=True)

        try:
            # Convertir a tabla Arrow para aprovechar particionado eficiente
            table = pa.Table.from_pandas(df)

            # Escribir dataset particionado
            # Formato Hive: year=2023/source_tag=INE/data.parquet
            pq.write_to_dataset(
                table,
                root_path=str(dataset_path),
                partition_cols=partition_cols,
                existing_data_behavior='overwrite_or_ignore'
                # 'overwrite_or_ignore' permite actualizaciones incrementales
            )

            self.logger.info(
                f"💾 Dataset guardado en: {dataset_path}\n"
                f"   Registros: {len(df)}\n"
                f"   Particiones: {partition_cols}\n"
                f"   Tamaño en disco: {self._get_dir_size(dataset_path):.2f} MB"
            )

            return dataset_path

        except Exception as e:
            self.logger.error(f"✗ Error guardando Parquet: {str(e)}")
            raise

    def load_from_parquet(
        self,
        dataset_name: str = "postal_code_data",
        filters: Optional[List[tuple]] = None
    ) -> pd.DataFrame:
        """
        Carga datos desde Parquet con filtros opcionales.

        Args:
            dataset_name: Nombre del dataset a cargar
            filters: Filtros PyArrow, ej: [('year', '=', 2023), ('source_tag', '=', 'INE')]

        Returns:
            DataFrame con datos filtrados

        Ejemplo:
            >>> dm = DataManager()
            >>> # Cargar solo datos de INE del 2023
            >>> df = dm.load_from_parquet(
            ...     filters=[('year', '=', 2023), ('source_tag', '=', 'INE')]
            ... )
        """
        dataset_path = self.output_dir / dataset_name

        if not dataset_path.exists():
            raise FileNotFoundError(
                f"Dataset no encontrado: {dataset_path}"
            )

        try:
            # Leer dataset particionado con filtros
            table = pq.read_table(
                str(dataset_path),
                filters=filters
            )

            df = table.to_pandas()

            self.logger.info(
                f"📂 Dataset cargado: {len(df)} registros desde {dataset_path}"
            )

            return df

        except Exception as e:
            self.logger.error(f"✗ Error cargando Parquet: {str(e)}")
            raise

    def get_execution_summary(self) -> pd.DataFrame:
        """
        Retorna un resumen de las ejecuciones de conectores.

        Returns:
            DataFrame con estadísticas de cada conector ejecutado
        """
        if not self.execution_log:
            return pd.DataFrame()

        return pd.DataFrame(self.execution_log)

    def _get_dir_size(self, path: Path) -> float:
        """
        Calcula el tamaño total de un directorio en MB.

        Args:
            path: Path del directorio

        Returns:
            Tamaño en megabytes
        """
        total_size = sum(
            f.stat().st_size
            for f in path.rglob('*')
            if f.is_file()
        )
        return total_size / (1024 * 1024)  # Bytes a MB
