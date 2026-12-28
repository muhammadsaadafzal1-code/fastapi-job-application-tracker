"""CRUD, validation, pipeline, search/filter/pagination tests."""

from __future__ import annotations


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_defaults_to_saved(client, make_application):
    created = make_application()
    assert created["status"] == "saved"
    assert created["id"] >= 1


def test_create_rejects_blank_company(client):
    response = client.post(
        "/applications", json={"company": "   ", "role": "Developer"}
    )
    assert response.status_code == 422


def test_create_rejects_bad_job_url(client):
    response = client.post(
        "/applications",
        json={"company": "Acme", "role": "Dev", "job_url": "notaurl"},
    )
    assert response.status_code == 422


def test_create_rejects_follow_up_before_applied(client):
    response = client.post(
        "/applications",
        json={
            "company": "Acme",
            "role": "Dev",
            "applied_date": "2026-12-10",
            "follow_up_date": "2026-12-01",
        },
    )
    assert response.status_code == 422


def test_get_missing_returns_404(client):
    assert client.get("/applications/9999").status_code == 404


def test_patch_updates_fields(client, make_application):
    created = make_application()
    response = client.patch(
        f"/applications/{created['id']}", json={"location": "Lahore (hybrid)"}
    )
    assert response.status_code == 200
    assert response.json()["location"] == "Lahore (hybrid)"
    assert response.json()["company"] == "Acme Cloud"


def test_delete_then_404(client, make_application):
    created = make_application()
    assert client.delete(f"/applications/{created['id']}").status_code == 204
    assert client.get(f"/applications/{created['id']}").status_code == 404


def test_valid_pipeline_walk(client, make_application):
    created = make_application()
    for target in ["applied", "screening", "interview", "offer"]:
        response = client.post(
            f"/applications/{created['id']}/transition", json={"status": target}
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == target


def test_skipping_a_stage_is_rejected(client, make_application):
    created = make_application()
    response = client.post(
        f"/applications/{created['id']}/transition", json={"status": "interview"}
    )
    assert response.status_code == 409
    assert "saved" in response.json()["detail"]


def test_rejection_allowed_from_any_active_stage(client, make_application):
    created = make_application(status="screening")
    response = client.post(
        f"/applications/{created['id']}/transition", json={"status": "rejected"}
    )
    assert response.status_code == 200


def test_terminal_status_has_no_exit(client, make_application):
    created = make_application(status="rejected")
    response = client.post(
        f"/applications/{created['id']}/transition", json={"status": "applied"}
    )
    assert response.status_code == 409


def test_patch_status_also_validates_transition(client, make_application):
    created = make_application()
    response = client.patch(
        f"/applications/{created['id']}", json={"status": "offer"}
    )
    assert response.status_code == 409


def test_search_filter_and_pagination(client, make_application):
    make_application(company="Acme Cloud", role="Backend Developer")
    make_application(company="Beta Labs", role="ML Engineer", status="applied")
    make_application(company="Acme Data", role="Data Analyst", status="applied")

    search = client.get("/applications", params={"q": "acme"}).json()
    assert search["total"] == 2

    by_status = client.get("/applications", params={"status": "applied"}).json()
    assert by_status["total"] == 2

    page = client.get(
        "/applications", params={"limit": 2, "offset": 2, "sort": "company",
                               "order": "asc"}
    ).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1
    assert page["items"][0]["company"] == "Beta Labs"


def test_invalid_status_filter_is_422(client):
    assert client.get("/applications", params={"status": "hired"}).status_code == 422
