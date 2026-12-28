"""Follow-up endpoint and CSV import tests."""

from __future__ import annotations

import io
from datetime import date, timedelta


def _seed_follow_ups(make_application):
    today = date.today()
    make_application(
        company="Overdue Co", status="applied",
        follow_up_date=(today - timedelta(days=2)).isoformat(),
    )
    make_application(
        company="Today Co", status="screening",
        follow_up_date=today.isoformat(),
    )
    make_application(
        company="Future Co", status="applied",
        follow_up_date=(today + timedelta(days=5)).isoformat(),
    )
    make_application(  # terminal: excluded even though overdue
        company="Closed Co", status="offer",
        follow_up_date=(today - timedelta(days=1)).isoformat(),
    )
    make_application(company="No Date Co", status="applied")


def test_follow_ups_all_sorted_soonest_first(client, make_application):
    _seed_follow_ups(make_application)
    companies = [a["company"] for a in client.get("/applications/follow-ups").json()]
    assert companies == ["Overdue Co", "Today Co", "Future Co"]


def test_follow_ups_overdue_today_upcoming(client, make_application):
    _seed_follow_ups(make_application)
    overdue = client.get(
        "/applications/follow-ups", params={"due": "overdue"}
    ).json()
    assert [a["company"] for a in overdue] == ["Overdue Co"]
    due_today = client.get(
        "/applications/follow-ups", params={"due": "today"}
    ).json()
    assert [a["company"] for a in due_today] == ["Today Co"]
    upcoming = client.get(
        "/applications/follow-ups", params={"due": "upcoming"}
    ).json()
    assert [a["company"] for a in upcoming] == ["Future Co"]


def test_follow_ups_reference_date_override(client, make_application):
    _seed_follow_ups(make_application)
    future = (date.today() + timedelta(days=10)).isoformat()
    overdue = client.get(
        "/applications/follow-ups", params={"due": "overdue", "on": future}
    ).json()
    assert len(overdue) == 3


def _upload(client, csv_text: str):
    return client.post(
        "/applications/import",
        files={"file": ("applications.csv", io.BytesIO(csv_text.encode()),
                        "text/csv")},
    )


def test_csv_import_happy_path(client):
    csv_text = (
        "company,role,status,applied_date,follow_up_date\n"
        "Acme Cloud,Backend Developer,applied,2026-12-01,2026-12-08\n"
        "Beta Labs,ML Engineer,saved,,\n"
    )
    response = _upload(client, csv_text)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "imported": 2, "skipped_duplicates": 0, "errors": []
    }
    assert client.get("/applications").json()["total"] == 2


def test_csv_import_skips_duplicates(client):
    csv_text = (
        "company,role,applied_date\n"
        "Acme Cloud,Backend Developer,2026-12-01\n"
        "acme cloud,backend developer,2026-12-01\n"
    )
    first = _upload(client, csv_text).json()
    assert first["imported"] == 1
    assert first["skipped_duplicates"] == 1
    second = _upload(client, csv_text).json()
    assert second["imported"] == 0
    assert second["skipped_duplicates"] == 2


def test_csv_import_reports_bad_rows(client):
    csv_text = (
        "company,role,status\n"
        "Acme Cloud,Backend Developer,applied\n"
        ",ML Engineer,applied\n"
        "Gamma,Data Analyst,hired\n"
    )
    result = _upload(client, csv_text).json()
    assert result["imported"] == 1
    assert [e["row"] for e in result["errors"]] == [3, 4]


def test_csv_import_requires_company_and_role_columns(client):
    response = _upload(client, "name,title\nAcme,Dev\n")
    assert response.status_code == 422
