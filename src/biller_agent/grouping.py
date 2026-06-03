from __future__ import annotations
from decimal import Decimal
from dataclasses import dataclass, field

@dataclass
class UnbilledLine:
    patient_id: int
    patient_name: str
    customer_id: int
    customer_name: str
    insurance_profile_id: int
    amount: Decimal

@dataclass
class PatientRef:
    patient_id: int
    customer_id: int
    customer_name: str
    insurance_profile_id: int

@dataclass
class BatchGroup:
    has_multiple_funding_sources: bool
    patients: list[PatientRef] = field(default_factory=list)
    line_count: int = 0
    total_amount: Decimal = field(default_factory=lambda: Decimal("0"))

@dataclass
class GroupingResult:
    groups: list[BatchGroup]
    ungroupable: list[UnbilledLine]

def group_into_batches(lines: list[UnbilledLine]) -> GroupingResult:
    """All lines with a valid insurance profile → one batch.
    Each (patient, insurance_profile) pair is deduped — matching .NET BreakJob logic
    where a patient billing to multiple insurers creates a separate PatientRef per
    insurer (SortBreakList sorts by JobID then InsuranceProfileID).
    Lines with no insurance profile (id=0 or None) are quarantined."""
    patients: list[PatientRef] = []
    seen_patient_profiles: set[tuple[int, int]] = set()
    insurer_ids: set[int] = set()
    ungroupable: list[UnbilledLine] = []
    line_count = 0
    total_amount = Decimal("0")

    for line in lines:
        if line.insurance_profile_id is None or line.insurance_profile_id == 0:
            ungroupable.append(line)
            continue
        insurer_ids.add(line.insurance_profile_id)
        line_count += 1
        total_amount += line.amount
        key = (line.patient_id, line.insurance_profile_id)
        if key not in seen_patient_profiles:
            seen_patient_profiles.add(key)
            patients.append(PatientRef(
                patient_id=line.patient_id, customer_id=line.customer_id,
                customer_name=line.customer_name,
                insurance_profile_id=line.insurance_profile_id))

    if not patients:
        return GroupingResult(groups=[], ungroupable=ungroupable)

    group = BatchGroup(
        has_multiple_funding_sources=len(insurer_ids) > 1,
        patients=patients,
        line_count=line_count,
        total_amount=total_amount)
    return GroupingResult(groups=[group], ungroupable=ungroupable)
