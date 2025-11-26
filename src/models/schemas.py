"""
Schemas - Definición de modelos de datos con Pydantic

Este módulo define el esquema unificado de datos del sistema.
Todos los conectores deben normalizar sus datos a este formato estándar,
garantizando consistencia y facilitando la integración de múltiples fuentes.
"""

from enum import Enum
from typing import Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, field_validator, ConfigDict


class QualityFlag(str, Enum):
    """
    Enumeración de niveles de calidad de datos.

    - EXACT: Dato obtenido directamente para ese código postal (sin interpolación)
    - ESTIMATED: Dato calculado mediante interpolación geoespacial o estadística
    - PARTIAL: Dato con cobertura incompleta o calidad dudosa
    - UNKNOWN: Calidad no determinada
    """
    EXACT = "EXACT"
    ESTIMATED = "ESTIMATED"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"


class MetricType(str, Enum):
    """
    Catálogo de tipos de métricas soportadas.

    Organización por categorías:
    - Demografía: population_*, age_*, households_*
    - Economía: income_*, unemployment_*, gdp_*
    - Clima: temperature_*, precipitation_*, sunshine_*
    - Infraestructura: distance_*, density_*, accessibility_*
    """
    # Demografía
    POPULATION_TOTAL = "population_total"
    POPULATION_DENSITY = "population_density"
    AGE_MEDIAN = "age_median"
    AGE_AVG = "age_avg"
    HOUSEHOLDS_TOTAL = "households_total"

    # Economía
    INCOME_AVG = "income_avg"
    INCOME_MEDIAN = "income_median"
    UNEMPLOYMENT_RATE = "unemployment_rate"
    GDP_PER_CAPITA = "gdp_per_capita"

    # Clima
    TEMPERATURE_AVG = "temperature_avg"
    TEMPERATURE_MAX = "temperature_max"
    TEMPERATURE_MIN = "temperature_min"
    PRECIPITATION_ANNUAL = "precipitation_annual"
    SUNSHINE_HOURS = "sunshine_hours"

    # Infraestructura & Geografía
    DISTANCE_TO_COAST_KM = "distance_to_coast_km"
    IS_BEACH_AREA = "is_beach_area"
    ELEVATION_M = "elevation_m"
    URBAN_DENSITY = "urban_density"


class PostalCodeRecord(BaseModel):
    """
    Modelo unificado de registro de datos por código postal.

    Este es el esquema central del sistema. Todos los datos procesados,
    independientemente de su origen, convergen a este formato.

    Beneficios del diseño:
    1. Estructura "estrecha" (long format): Facilita agregaciones y pivotes
    2. Trazabilidad completa: source_tag + year + quality_flag
    3. Validaciones automáticas: Pydantic valida tipos y constraints
    4. Extensibilidad: metadata permite almacenar info adicional sin cambiar el schema

    Atributos:
        postal_code: Código postal (formato depende del país, ej: "28001" para España)
        metric_key: Tipo de métrica (usar enum MetricType cuando sea posible)
        metric_value: Valor numérico de la métrica
        year: Año de referencia del dato
        source_tag: Identificador de la fuente (ej: "INE", "AEMET", "CATASTRO")
        quality_flag: Indicador de calidad/confiabilidad del dato
        country_code: Código ISO 3166-1 alpha-2 del país (ej: "ES", "FR", "US")
        metadata: Diccionario flexible para información adicional específica
        created_at: Timestamp de creación del registro
    """

    model_config = ConfigDict(
        # Permitir validación estricta
        str_strip_whitespace=True,
        # Congelar después de creación (immutability)
        frozen=False,
        # Usar enum values en serialización
        use_enum_values=True
    )

    postal_code: str = Field(
        ...,
        min_length=4,
        max_length=10,
        description="Código postal normalizado"
    )

    metric_key: str = Field(
        ...,
        min_length=3,
        description="Identificador de la métrica (preferir enum MetricType)"
    )

    metric_value: float = Field(
        ...,
        description="Valor numérico de la métrica"
    )

    year: int = Field(
        ...,
        ge=2000,
        le=2100,
        description="Año de referencia del dato"
    )

    source_tag: str = Field(
        ...,
        min_length=2,
        max_length=50,
        description="Identificador de la fuente de datos"
    )

    quality_flag: QualityFlag = Field(
        default=QualityFlag.UNKNOWN,
        description="Indicador de calidad del dato"
    )

    country_code: str = Field(
        default="ES",
        min_length=2,
        max_length=2,
        description="Código ISO de país (alpha-2)"
    )

    metadata: Optional[Dict[str, Any]] = Field(
        default_factory=dict,
        description="Información adicional específica de la fuente"
    )

    created_at: datetime = Field(
        default_factory=datetime.now,
        description="Timestamp de creación del registro"
    )

    @field_validator('postal_code')
    @classmethod
    def validate_postal_code(cls, v: str) -> str:
        """
        Valida y normaliza el código postal.

        - Elimina espacios y guiones
        - Convierte a mayúsculas (para países con letras como UK)
        """
        normalized = v.replace(" ", "").replace("-", "").upper()

        if not normalized:
            raise ValueError("Código postal no puede estar vacío")

        return normalized

    @field_validator('country_code')
    @classmethod
    def validate_country_code(cls, v: str) -> str:
        """Normaliza código de país a mayúsculas."""
        return v.upper()

    @field_validator('metric_value')
    @classmethod
    def validate_metric_value(cls, v: float) -> float:
        """Valida que el valor sea un número válido (no NaN ni infinito)."""
        if not isinstance(v, (int, float)):
            raise ValueError(f"metric_value debe ser numérico, recibido: {type(v)}")

        # Comprobar NaN e infinito
        if v != v:  # NaN check
            raise ValueError("metric_value no puede ser NaN")

        if v == float('inf') or v == float('-inf'):
            raise ValueError("metric_value no puede ser infinito")

        return float(v)

    def to_dict(self) -> Dict[str, Any]:
        """
        Convierte el registro a diccionario (útil para DataFrame).

        Returns:
            Diccionario con todos los campos del registro
        """
        # Con use_enum_values=True, los enums ya son strings
        # Pero usamos .value si es enum, o el valor directo si ya es string
        quality_flag_value = (
            self.quality_flag.value
            if isinstance(self.quality_flag, Enum)
            else self.quality_flag
        )

        return {
            'postal_code': self.postal_code,
            'metric_key': self.metric_key,
            'metric_value': self.metric_value,
            'year': self.year,
            'source_tag': self.source_tag,
            'quality_flag': quality_flag_value,
            'country_code': self.country_code,
            'metadata': self.metadata,
            'created_at': self.created_at
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'PostalCodeRecord':
        """
        Crea un registro desde un diccionario con validación.

        Args:
            data: Diccionario con los campos del registro

        Returns:
            Instancia validada de PostalCodeRecord
        """
        return cls(**data)

    def __repr__(self) -> str:
        """Representación legible del registro."""
        return (
            f"PostalCodeRecord(postal_code='{self.postal_code}', "
            f"metric_key='{self.metric_key}', "
            f"value={self.metric_value}, "
            f"year={self.year}, "
            f"source='{self.source_tag}', "
            f"quality={self.quality_flag.value})"
        )


# Funciones helper para conversión DataFrame <-> Pydantic

def records_to_dataframe(records: list[PostalCodeRecord]) -> 'pd.DataFrame':
    """
    Convierte una lista de PostalCodeRecord a DataFrame.

    Args:
        records: Lista de registros validados

    Returns:
        DataFrame con todos los registros
    """
    import pandas as pd
    return pd.DataFrame([r.to_dict() for r in records])


def dataframe_to_records(df: 'pd.DataFrame') -> list[PostalCodeRecord]:
    """
    Convierte un DataFrame a lista de PostalCodeRecord con validación.

    Args:
        df: DataFrame con columnas del schema

    Returns:
        Lista de registros validados

    Raises:
        ValidationError: Si algún registro no cumple las validaciones
    """
    return [PostalCodeRecord.from_dict(row) for row in df.to_dict('records')]
