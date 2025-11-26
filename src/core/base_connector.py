"""
BaseConnector - Clase abstracta para conectores de datos

Este módulo define la interfaz base que todos los conectores deben implementar.
Proporciona funcionalidades comunes como:
- Gestión de descargas HTTP con reintentos automáticos
- Manejo robusto de errores sin romper el pipeline completo
- Almacenamiento temporal de recursos descargados
"""

import logging
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, Dict, Any
import requests
import pandas as pd

logger = logging.getLogger(__name__)


class BaseConnector(ABC):
    """
    Clase abstracta base para todos los conectores de datos.

    Implementa el patrón Template Method donde download_resource() proporciona
    la lógica común de descarga, y transform() debe ser implementado por cada
    conector específico para normalizar los datos al formato estándar.

    Atributos:
        name: Identificador único del conector
        source_tag: Etiqueta de origen para trazabilidad de datos
        temp_dir: Directorio temporal para almacenar descargas
    """

    def __init__(self, name: str, source_tag: str, temp_dir: Path = Path("data/raw")):
        """
        Inicializa el conector base.

        Args:
            name: Nombre identificativo del conector
            source_tag: Tag que se asignará a los datos procesados
            temp_dir: Directorio para almacenar archivos temporales
        """
        self.name = name
        self.source_tag = source_tag
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(f"{__name__}.{name}")

    def download_resource(
        self,
        url: str,
        target_filename: str,
        max_retries: int = 3,
        timeout: int = 30,
        headers: Optional[Dict[str, str]] = None
    ) -> Optional[Path]:
        """
        Descarga un recurso HTTP con reintentos automáticos y gestión de errores.

        Estrategia de reintentos: Exponential backoff (2s, 4s, 8s...)

        Args:
            url: URL del recurso a descargar
            target_filename: Nombre del archivo de destino
            max_retries: Número máximo de reintentos
            timeout: Timeout en segundos para la petición HTTP
            headers: Headers HTTP adicionales (ej: API keys)

        Returns:
            Path del archivo descargado o None si falla tras todos los reintentos
        """
        target_path = self.temp_dir / target_filename

        for attempt in range(1, max_retries + 1):
            try:
                self.logger.info(
                    f"Descargando {url} (intento {attempt}/{max_retries})..."
                )

                response = requests.get(
                    url,
                    timeout=timeout,
                    headers=headers or {},
                    stream=True  # Para archivos grandes
                )
                response.raise_for_status()

                # Escribir el archivo en disco
                with open(target_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)

                self.logger.info(f"✓ Descarga exitosa: {target_path}")
                return target_path

            except requests.RequestException as e:
                self.logger.warning(
                    f"✗ Intento {attempt} fallido: {str(e)}"
                )

                if attempt < max_retries:
                    # Exponential backoff: 2, 4, 8 segundos
                    wait_time = 2 ** attempt
                    self.logger.info(f"Reintentando en {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    self.logger.error(
                        f"✗ Descarga fallida tras {max_retries} intentos: {url}"
                    )
                    return None

            except Exception as e:
                self.logger.error(f"✗ Error inesperado: {str(e)}")
                return None

        return None

    @abstractmethod
    def transform(self, raw_data_path: Path, **kwargs) -> pd.DataFrame:
        """
        Transforma datos crudos al formato estándar del sistema.

        Este método debe ser implementado por cada conector específico para:
        1. Leer el formato específico (CSV, JSON, SHP, etc.)
        2. Limpiar y normalizar los datos
        3. Mapear columnas al esquema estándar
        4. Aplicar validaciones de calidad

        Args:
            raw_data_path: Path al archivo de datos crudos descargado
            **kwargs: Parámetros adicionales específicos del conector

        Returns:
            DataFrame con datos normalizados

        Raises:
            NotImplementedError: Si no se implementa en la subclase
        """
        raise NotImplementedError(
            f"El conector {self.name} debe implementar el método transform()"
        )

    def execute(self, **kwargs) -> Optional[pd.DataFrame]:
        """
        Ejecuta el flujo completo del conector: descarga + transformación.

        Este método orquesta el proceso completo y captura errores para evitar
        que un conector fallido rompa todo el pipeline.

        Args:
            **kwargs: Parámetros pasados a métodos específicos

        Returns:
            DataFrame procesado o None si el proceso falla
        """
        try:
            self.logger.info(f"▶ Ejecutando conector: {self.name}")

            # Intentar obtener datos (implementado por subclase)
            df = self.get_data(**kwargs)

            if df is None or df.empty:
                self.logger.warning(f"✗ No se obtuvieron datos de {self.name}")
                return None

            self.logger.info(
                f"✓ Conector {self.name} completado: {len(df)} registros"
            )
            return df

        except Exception as e:
            self.logger.error(
                f"✗ Error en conector {self.name}: {str(e)}",
                exc_info=True
            )
            # NO propagamos la excepción - el pipeline debe continuar
            return None

    @abstractmethod
    def get_data(self, **kwargs) -> Optional[pd.DataFrame]:
        """
        Método abstracto que cada conector implementa con su lógica específica.

        Típicamente este método:
        1. Descarga recursos usando download_resource()
        2. Transforma usando transform()
        3. Retorna DataFrame normalizado

        Args:
            **kwargs: Parámetros específicos del conector

        Returns:
            DataFrame con datos procesados
        """
        raise NotImplementedError(
            f"El conector {self.name} debe implementar el método get_data()"
        )
