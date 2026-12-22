"""Traceable engineering-result envelope and maturity classification."""
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timezone


class ResultLevel(str, Enum):
    SCREENING = "screening"
    ENGINEERING_ESTIMATE = "engineering_estimate"
    SIMULATION = "simulation"
    VALIDATED_PREDICTION = "validated_prediction"


class ResultStatus(str, Enum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    FAILED = "failed"
    NOT_CONVERGED = "not_converged"


@dataclass
class EngineeringResult:
    name: str
    level: ResultLevel
    status: ResultStatus
    inputs: dict = field(default_factory=dict)
    assumptions: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    method: str = ""
    method_version: str = ""
    convergence: dict = field(default_factory=dict)
    evidence: list = field(default_factory=list)
    outputs: dict = field(default_factory=dict)
    created_utc: str = ""

    def __post_init__(self):
        if not str(self.name).strip():
            raise ValueError("Result name is required.")
        if not isinstance(self.level, ResultLevel):
            self.level = ResultLevel(self.level)
        if not isinstance(self.status, ResultStatus):
            self.status = ResultStatus(self.status)
        if self.level == ResultLevel.VALIDATED_PREDICTION and not self.evidence:
            raise ValueError("Validated predictions require traceable validation evidence.")
        if self.status == ResultStatus.COMPLETE and self.level == ResultLevel.SIMULATION:
            if self.convergence.get("converged") is not True:
                raise ValueError("A complete simulation result must explicitly report convergence.")
        if not self.created_utc:
            self.created_utc = datetime.now(timezone.utc).isoformat()

    def to_dict(self):
        return {
            "schema_version": 1,
            "name": self.name,
            "level": self.level.value,
            "status": self.status.value,
            "inputs": dict(self.inputs),
            "assumptions": list(self.assumptions),
            "warnings": list(self.warnings),
            "method": self.method,
            "method_version": self.method_version,
            "convergence": dict(self.convergence),
            "evidence": list(self.evidence),
            "outputs": dict(self.outputs),
            "created_utc": self.created_utc,
        }
