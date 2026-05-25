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
class InsurerGroup:
    insurance_profile_id: int
    patients: list[PatientRef] = field(default_factory=list)
    line_count: int = 0
    total_amount: Decimal = field(default_factory=lambda: Decimal("0"))

@dataclass
class GroupingResult:
    groups: list[InsurerGroup]
    ungroupable: list[UnbilledLine]

def group_by_insurer(lines: list[UnbilledLine]) -> GroupingResult:
    groups: dict[int, InsurerGroup] = {}
    seen_patients: dict[int, set[int]] = {}   # insurer -> patient ids
    ungroupable: list[UnbilledLine] = []

    for line in lines:
        ipid = line.insurance_profile_id
        if ipid is None or ipid == 0:        # 0 or None -> no insurer
            ungroupable.append(line)
            continue
        g = groups.setdefault(ipid, InsurerGroup(insurance_profile_id=ipid))
        seen = seen_patients.setdefault(ipid, set())
        g.line_count += 1
        g.total_amount += line.amount
        if line.patient_id not in seen:
            seen.add(line.patient_id)
            g.patients.append(PatientRef(
                patient_id=line.patient_id, customer_id=line.customer_id,
                customer_name=line.customer_name, insurance_profile_id=ipid))

    return GroupingResult(groups=list(groups.values()), ungroupable=ungroupable)
