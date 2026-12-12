"""Tests for Legacy CSV Hygiene Gate, quarantine logic, and location-entropy drift."""

from backend.ingestion.hygiene import compute_ghost_inventory_drift, parse_and_audit_csv


def test_messy_csv_quarantines_duplicate_bins_and_missing_scans():
    csv_text = (
        "ItemCode,Description,Category,Storage_Zone,Temperature,Slot,OnHand,Exp_Days,Scan_Status,error_rate\n"
        "LK-B-3001,Kelaniya Raincoat,RAIN_GEAR,STATIC_BC_CORE,AMBIENT,A06-R01-L1,120,180,VERIFIED,0.02\n"
        "LK-B-3002,Storm Umbrella,RAIN_GEAR,STATIC_BC_CORE,AMBIENT,A06-R01-L1,90,180,MISSING,0.28\n"
        "LK-B-3003,Rubber Gumboots,RAIN_GEAR,STATIC_BC_CORE,AMBIENT,A07-R02-L1,-5,180,VERIFIED,0.01\n"
    ).encode("utf-8")

    report = parse_and_audit_csv(csv_text)
    assert report.total_rows == 3
    assert report.missing_scan_count == 1
    assert report.duplicate_bin_count == 1
    assert "LK-B-3002" in report.quarantined_skus
    assert "LK-B-3003" in report.quarantined_skus
    assert report.c_error_by_sku["LK-B-3002"] >= 6.5


def test_location_entropy_drift_qr_vs_unverified():
    naive = compute_ghost_inventory_drift(moves_per_shift=32, shifts=30, use_qr_checkin=False)
    myco = compute_ghost_inventory_drift(moves_per_shift=8, shifts=30, use_qr_checkin=True)
    assert myco["final_accuracy_pct"] > 99.0
    assert naive["final_accuracy_pct"] < myco["final_accuracy_pct"]
