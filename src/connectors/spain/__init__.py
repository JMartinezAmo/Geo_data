"""
Spain Connectors - Conectores específicos para fuentes de datos de España
"""

from .ine_padron import INEPadronConnector
from .aemet import AEMETConnector
from .geo import GeoConnector

__all__ = ["INEPadronConnector", "AEMETConnector", "GeoConnector"]
