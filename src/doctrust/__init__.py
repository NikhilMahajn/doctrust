"""DocTrust academic document verification system."""

from doctrust.models import (
    DocumentDecision,
    DocumentStatus,
    ExtractedField,
    ExtractionResult,
    FieldDecision,
    FieldDecisionStatus,
    Readability,
    Severity,
    ValidationIssue,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "DocumentDecision",
    "DocumentStatus",
    "ExtractedField",
    "ExtractionResult",
    "FieldDecision",
    "FieldDecisionStatus",
    "Readability",
    "Severity",
    "ValidationIssue",
]
