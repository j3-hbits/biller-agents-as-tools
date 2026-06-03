from decimal import Decimal
from biller_agent.grouping import UnbilledLine, group_into_batches

def L(pid, ipid, amount, cust=54139, cname="Acme"):
    return UnbilledLine(patient_id=pid, patient_name=f"P{pid}", customer_id=cust,
                        customer_name=cname, insurance_profile_id=ipid,
                        amount=Decimal(str(amount)))

def test_all_lines_become_one_batch():
    """All lines regardless of customer or insurer → one batch."""
    lines = [L(1, 500, 10.0, cust=100, cname="Alpha"),
             L(2, 777, 20.0, cust=200, cname="Beta"),
             L(3, 500, 5.0,  cust=100, cname="Alpha")]

    result = group_into_batches(lines)

    assert len(result.groups) == 1
    g = result.groups[0]
    assert g.line_count == 3
    assert g.total_amount == Decimal("35.0")
    assert {p.patient_id for p in g.patients} == {1, 2, 3}
    assert result.ungroupable == []

def test_multiple_funding_sources_flag():
    """Multiple distinct insurance profile IDs → has_multiple_funding_sources=True."""
    lines = [L(1, 500, 10.0), L(2, 777, 20.0)]
    result = group_into_batches(lines)
    assert result.groups[0].has_multiple_funding_sources is True

def test_single_funding_source_flag():
    """All same insurance profile ID → has_multiple_funding_sources=False."""
    lines = [L(1, 500, 10.0), L(2, 500, 20.0)]
    result = group_into_batches(lines)
    assert result.groups[0].has_multiple_funding_sources is False

def test_deduplicates_patients():
    """Same (patient, insurance_profile) pair → listed once; different profile → separate entry."""
    lines = [L(1, 500, 10.0), L(1, 500, 5.0), L(1, 777, 8.0)]
    result = group_into_batches(lines)
    assert result.groups[0].line_count == 3
    assert result.groups[0].total_amount == Decimal("23.0")
    # patient 1 bills to TWO insurance profiles → two PatientRef entries
    assert len(result.groups[0].patients) == 2
    assert {p.insurance_profile_id for p in result.groups[0].patients} == {500, 777}

def test_same_patient_same_profile_deduped():
    """Multiple lines for identical (patient, insurance_profile) → one PatientRef."""
    lines = [L(1, 500, 10.0), L(1, 500, 5.0), L(1, 500, 3.0)]
    result = group_into_batches(lines)
    assert len(result.groups[0].patients) == 1

def test_quarantines_lines_with_no_insurer():
    lines = [L(1, 500, 10.0), L(9, 0, 99.0)]
    result = group_into_batches(lines)
    assert len(result.groups) == 1
    assert len(result.ungroupable) == 1
    assert result.ungroupable[0].patient_id == 9

def test_quarantines_lines_with_none_insurer():
    lines = [L(1, 500, 10.0), L(9, None, 99.0)]
    result = group_into_batches(lines)
    assert len(result.groups) == 1
    assert len(result.ungroupable) == 1
    assert result.ungroupable[0].patient_id == 9

def test_empty_input_returns_no_groups():
    result = group_into_batches([])
    assert result.groups == []
    assert result.ungroupable == []
