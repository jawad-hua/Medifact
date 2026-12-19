"""Frontend integration coverage: every sidebar link resolves to a real page and brand assets exist."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
PORTAL = FRONTEND / "src" / "components" / "Portal.tsx"


def test_sidebar_navigation_links_all_have_pages():
    source = PORTAL.read_text(encoding="utf-8")
    hrefs = set(re.findall(r'href:\s*"(/[^"]+)"', source))
    assert hrefs, "expected navigation hrefs in Portal.tsx"

    # Role-appropriate grouping exists
    for section in ["Main", "Medical Records", "Medication Management", "Health Intelligence", "Patient Services", "Account", "Clinical", "Connect"]:
        assert f'title: "{section}"' in source, f"missing navigation section {section}"
    # Collapsible sidebar and logo are wired in
    assert "medifact_sidebar_collapsed" in source
    assert "/logo.png" in source

    for href in sorted(hrefs):
        rel = href.lstrip("/")
        page = FRONTEND / "src" / "app" / rel / "page.tsx"
        assert page.exists(), f"sidebar link {href} has no page at {page}"
        assert page.stat().st_size > 80, f"page for {href} looks empty"

    # Patient and doctor areas stay separated in the navigation source
    patient_block = source.split("const patientGroups")[1].split("const doctorGroups")[0]
    doctor_block = source.split("const doctorGroups")[1].split("function NotificationBell")[0]
    assert "/patient/records" in patient_block and "/patient/records" not in doctor_block
    assert "/doctor/patients" in doctor_block and "/doctor/patients" not in patient_block
    assert "/patient/export" in patient_block and "/patient/export" not in doctor_block


def test_brand_logo_assets_and_metadata_exist():
    public = FRONTEND / "public"
    for name in ("logo.png", "logo-192.png", "icon.png", "favicon.ico"):
        path = public / name
        assert path.exists() and path.stat().st_size > 500, f"missing brand asset {name}"
    layout = (FRONTEND / "src" / "app" / "layout.tsx").read_text(encoding="utf-8")
    assert "favicon.ico" in layout and "logo" in layout
    landing = (FRONTEND / "src" / "app" / "page.tsx").read_text(encoding="utf-8")
    assert "/logo.png" in landing


def test_new_feature_pages_are_implemented_not_placeholders():
    expectations = {
        "patient/search/page.tsx": ["/api/patient/search", "Intent"],
        "patient/calendar/page.tsx": ["/api/medications/calendar.ics", "Download"],
        "patient/labs/trends/page.tsx": ["/api/patient/labs/trends", "LineChart"],
        "patient/insights/page.tsx": ["/api/patient/insights", "flagged_lab_results"],
        "patient/agents/page.tsx": ["/api/ai/agents/runs", "duration_ms"],
        "patient/summary/page.tsx": ["/api/patient/summary/pdf", "bilingual"],
        "patient/export/page.tsx": ["/api/patient/export/archive", "JSON"],
        "patient/notifications/page.tsx": ["/api/patient/notifications", "read-all"],
        "patient/preferences/page.tsx": ["/api/patient/preferences", "summary_language"],
        "patient/medications/schedule/page.tsx": ["MedicationsWorkspace", "today"],
        "patient/medications/adherence/page.tsx": ["MedicationsWorkspace", "adherence"],
    }
    app = FRONTEND / "src" / "app"
    for rel, needles in expectations.items():
        path = app / rel
        assert path.exists(), f"missing page {rel}"
        content = path.read_text(encoding="utf-8")
        for needle in needles:
            assert needle in content, f"{rel} does not reference {needle}"


def test_existing_pages_integrate_new_backend_features():
    app = FRONTEND / "src" / "app"
    labs = (app / "patient" / "labs" / "page.tsx").read_text(encoding="utf-8")
    assert "/api/patient/labs/explain" in labs
    assert "range_status" in labs
    upload = (app / "patient" / "records" / "upload" / "page.tsx").read_text(encoding="utf-8")
    assert "10 MB" in upload and "duplicate" in upload.lower() and 'fd.append("force"' in upload
    assistant = (app / "patient" / "assistant" / "page.tsx").read_text(encoding="utf-8")
    assert "MockLLM" in assistant and "safety_outcome" in assistant and "agent_trace" in assistant
    medications = (FRONTEND / "src" / "components" / "MedicationsWorkspace.tsx").read_text(encoding="utf-8")
    assert "missed" in medications.lower()
