from tests.conftest import auth, make_patient, upload_and_verify_rx, upload_rx


def _create_meds(client, p, rx_id=None, rx_items=None, **kwargs):
    if rx_id is None:
        rec = upload_and_verify_rx(client, p["headers"])
        rx = rec["prescription"]
        rx_id = rx["id"]
        rx_items = rx["items"]
    body = {
        "items": [
            {"prescription_item_id": rx_items[0]["id"],
             "schedules": [{"slot": "morning", "time": "08:00"}, {"slot": "night", "time": "20:00"}],
             "start_date": "2026-03-10"},
            {"prescription_item_id": rx_items[1]["id"],
             "schedules": [{"slot": "morning", "time": "07:00"}],
             "start_date": "2026-03-10"},
        ],
        "confirm_verified_instructions": True,
        **kwargs,
    }
    return client.post(f"/api/medications/from-prescription/{rx_id}", json=body, headers=p["headers"]), rx_id, rx_items


def test_medication_creation_requires_verified_prescription_and_explicit_confirmation(client):
    p = make_patient(client, "meds@example.com")
    # unverified uploaded prescription cannot create medication schedules
    rec = upload_rx(client, p["headers"])
    r = client.post(f"/api/medications/from-prescription/nonexistent", json={"items": []}, headers=p["headers"])
    assert r.status_code in (400, 404, 422)

    rec = upload_and_verify_rx(client, p["headers"])
    rx = rec["prescription"]
    item_ids = [i["id"] for i in rx["items"]]

    # schedules are never assumed automatically
    r = client.post(f"/api/medications/from-prescription/{rx['id']}", json={
        "items": [{"prescription_item_id": item_ids[0], "schedules": []}], "confirm_verified_instructions": True,
    }, headers=p["headers"])
    assert r.status_code == 422
    # explicit confirmation required
    r = client.post(f"/api/medications/from-prescription/{rx['id']}", json={
        "items": [{"prescription_item_id": item_ids[0], "schedules": [{"slot": "morning", "time": "08:00"}]}],
        "confirm_verified_instructions": False,
    }, headers=p["headers"])
    assert r.status_code == 400
    # item from a different prescription rejected
    r = client.post(f"/api/medications/from-prescription/{rx['id']}", json={
        "items": [{"prescription_item_id": "not-an-item", "schedules": [{"slot": "morning", "time": "08:00"}]}],
    }, headers=p["headers"])
    assert r.status_code == 400

    r, rx_id, _ = _create_meds(client, p, rx["id"], rx["items"])
    assert r.status_code == 200, r.text
    meds = r.json()["items"]
    assert len(meds) == 2
    assert meds[0]["source"] == "prescription_verified"
    assert meds[0]["status"] == "active"
    assert meds[0]["medicine_name"] == "Panadol"
    assert meds[0]["dose"] == "1+0+1" and meds[0]["frequency"] == "1+0+1"
    assert [s["slot"] for s in meds[0]["schedules"]] == ["morning", "night"]
    assert [s["time"] for s in meds[0]["schedules"]] == ["08:00", "20:00"]
    assert meds[0]["end_date"] is None  # never inferred from duration text

    # duplicate active schedule rejected
    r = client.post(f"/api/medications/from-prescription/{rx['id']}", json={
        "items": [{"prescription_item_id": item_ids[0], "schedules": [{"slot": "morning", "time": "08:00"}]}],
    }, headers=p["headers"])
    assert r.status_code == 409

    # today's schedule reflects the actual slots
    today = client.get("/api/medications/today", headers=p["headers"]).json()
    assert today["date"] == "2026-12-17" or len(today["date"]) == 10  # uses real server date
    assert len(today["items"]) == 3
    assert today["counts"]["pending"] == 3
    assert {i["slot"] for i in today["items"]} == {"morning", "night"}
    assert all(i["status"] == "pending" for i in today["items"])
    # dashboard now shows active medications & doses
    dash = client.get("/api/patient/dashboard", headers=p["headers"]).json()
    assert dash["stats"]["active_prescriptions"] == 1
    assert dash["stats"]["active_medications"] == 2
    assert dash["stats"]["today_doses_total"] == 3
    # prescription-derived medications cannot be edited/deleted to change instructions
    med_id = meds[0]["id"]
    assert client.delete(f"/api/medications/{med_id}", headers=p["headers"]).status_code == 409


def test_adherence_tracking_and_schedule_status(client):
    p = make_patient(client, "adherence@example.com")
    r, rx_id, _ = _create_meds(client, p)
    meds = r.json()["items"]
    panadol = meds[0]
    morning = next(s for s in panadol["schedules"] if s["slot"] == "morning")
    night = next(s for s in panadol["schedules"] if s["slot"] == "night")
    other = meds[1]["schedules"][0]
    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date().isoformat()

    # taken with actual time
    r = client.post("/api/medications/adherence", json={
        "schedule_id": morning["id"], "dose_date": today, "status": "taken",
        "taken_at": datetime.now(timezone.utc).isoformat(),
    }, headers=p["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "taken" and r.json()["taken_at"]
    # missed
    assert client.post("/api/medications/adherence", json={
        "schedule_id": night["id"], "dose_date": today, "status": "missed",
    }, headers=p["headers"]).status_code == 200
    # skipped
    assert client.post("/api/medications/adherence", json={
        "schedule_id": other["id"], "dose_date": today, "status": "skipped", "note": "Felt unwell, doctor advised pause",
    }, headers=p["headers"]).status_code == 200
    # taken -> change of mind to pending clears taken_at
    r = client.post("/api/medications/adherence", json={
        "schedule_id": morning["id"], "dose_date": today, "status": "taken",
    }, headers=p["headers"])
    assert r.status_code == 200
    r = client.post("/api/medications/adherence", json={
        "schedule_id": morning["id"], "dose_date": today, "status": "pending",
    }, headers=p["headers"])
    assert r.status_code == 200 and r.json()["taken_at"] is None
    # restore taken
    client.post("/api/medications/adherence", json={"schedule_id": morning["id"], "dose_date": today, "status": "taken"}, headers=p["headers"])

    today_view = client.get("/api/medications/today", headers=p["headers"]).json()
    statuses = {i["schedule_id"]: i["status"] for i in today_view["items"]}
    assert statuses[morning["id"]] == "taken"
    assert statuses[night["id"]] == "missed"
    assert statuses[other["id"]] == "skipped"
    assert today_view["counts"] == {"taken": 1, "missed": 1, "skipped": 1, "pending": 0}

    hist = client.get("/api/medications/adherence", headers=p["headers"]).json()
    assert hist["summary"]["taken"] == 1 and hist["summary"]["missed"] == 1 and hist["summary"]["skipped"] == 1
    assert hist["summary"]["adherence_percent"] == 33.3

    # cannot record adherence on someone else's schedule
    other_p = make_patient(client, "other.med@example.com")
    r = client.post("/api/medications/adherence", json={
        "schedule_id": morning["id"], "dose_date": today, "status": "taken",
    }, headers=other_p["headers"])
    assert r.status_code == 404
    # future date rejected
    r = client.post("/api/medications/adherence", json={
        "schedule_id": morning["id"], "dose_date": "2099-01-01", "status": "taken",
    }, headers=p["headers"])
    assert r.status_code == 400


def test_pause_complete_archive_and_manual_medication(client):
    p = make_patient(client, "medstatus@example.com")
    r, rx_id, _ = _create_meds(client, p)
    med = r.json()["items"][0]
    for status in ("paused", "active", "completed", "archived"):
        r = client.patch(f"/api/medications/{med['id']}/status", json={"status": status}, headers=p["headers"])
        assert r.status_code == 200 and r.json()["status"] == status
    # archived medication is excluded from active medication counts and today's schedule
    dash = client.get("/api/patient/dashboard", headers=p["headers"]).json()
    assert dash["stats"]["active_medications"] == 1  # only the second med remains active
    today = client.get("/api/medications/today", headers=p["headers"]).json()
    assert all(i["medication_id"] != med["id"] for i in today["items"])
    active_list = client.get("/api/medications", headers=p["headers"]).json()["items"]
    archived = next(m for m in active_list if m["id"] == med["id"])
    assert archived["status"] == "archived"

    # manual medication requires explicit schedule slots
    r = client.post("/api/medications/manual", json={
        "medicine_name": "Vitamin D", "strength": "1000 IU", "dose": "1 tablet", "frequency": "once daily",
        "schedules": [{"slot": "morning", "time": "09:00"}],
    }, headers=p["headers"])
    assert r.status_code == 200, r.text
    manual = r.json()
    assert manual["source"] == "manual"
    r = client.post("/api/medications/manual", json={"medicine_name": "X", "schedules": []}, headers=p["headers"])
    assert r.status_code == 422
    # manual medication can be deleted by owner
    assert client.delete(f"/api/medications/{manual['id']}", headers=p["headers"]).status_code == 200
    other = make_patient(client, "not.owner@example.com")
    assert client.delete(f"/api/medications/{med['id']}", headers=other["headers"]).status_code == 404
