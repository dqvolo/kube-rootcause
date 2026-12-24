"""
src/ingestion/__init__.py — Package exports for alert ingestion and webhook routing.
"""

from ingestion.dedup import AlertDeduplicator, deduplicator
from ingestion.models import AlertEvent, AlertmanagerWebhookPayload, GenericAlertPayload
from ingestion.router import router as webhook_router

__all__ = [
    "AlertDeduplicator",
    "AlertEvent",
    "AlertmanagerWebhookPayload",
    "GenericAlertPayload",
    "deduplicator",
    "webhook_router",
]
