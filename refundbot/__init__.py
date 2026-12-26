"""Smart Refund Support — grounded, guarded, multi-provider refund triage."""
from .pipeline import compare_modes, triage
from .schemas import Decision, Mode, TriageRequest, TriageResult

__version__ = "1.0.0"
__all__ = ["triage", "compare_modes", "TriageRequest", "TriageResult", "Decision", "Mode"]
