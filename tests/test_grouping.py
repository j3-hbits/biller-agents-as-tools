from decimal import Decimal
from biller_agent.grouping import UnbilledLine, group_by_insurer

def L(pid, ipid, amount, cust=54139, cname="Acme"):
    return UnbilledLine(patient_id=pid, patient_name=f"P{pid}", customer_id=cust,
                        customer_name=cname, insurance_profile_id=ipid,
                        amount=Decimal(str(amount)))

def test_groups_by_insurer_and_dedups_patients():
    lines = [L(1, 500, 10.0), L(1, 500, 5.0), L(2, 500, 20.0), L(3, 777, 7.0)]

    result = group_by_insurer(lines)

    assert len(result.groups) == 2
    g500 = next(g for g in result.groups if g.insurance_profile_id == 500)
    assert g500.line_count == 3
    assert g500.total_amount == Decimal("35.0")
    assert {p.patient_id for p in g500.patients} == {1, 2}   # patient 1 deduped
    assert result.ungroupable == []

def test_quarantines_lines_with_no_insurer():
    lines = [L(1, 500, 10.0), L(9, 0, 99.0)]

    result = group_by_insurer(lines)

    assert len(result.groups) == 1
    assert len(result.ungroupable) == 1
    assert result.ungroupable[0].patient_id == 9

def test_quarantines_lines_with_none_insurer():
    lines = [L(1, 500, 10.0), L(9, None, 99.0)]

    result = group_by_insurer(lines)

    assert len(result.groups) == 1
    assert len(result.ungroupable) == 1
    assert result.ungroupable[0].patient_id == 9
