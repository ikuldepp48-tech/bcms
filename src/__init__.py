"""
BCMS - Business Consulting Memory System
Core Package
"""

__version__ = "0.1.0"
__author__ = "BCMS Agent"

from .source_manager import SourceManager
from .knowledge_unit import KnowledgeUnitManager
from .freshness_manager import FreshnessManager
from .query_pipeline import QueryPipeline

__all__ = [
    "SourceManager",
    "KnowledgeUnitManager",
    "FreshnessManager",
    "QueryPipeline",
]
