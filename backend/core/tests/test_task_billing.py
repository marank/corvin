"""Tasks on invoices: completed with fixed hours (one line) or billed through their entries."""

from datetime import date
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from core.models import HourlyRate, Invoice, Task


@pytest.fixture
def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def rate(user):
    return HourlyRate.objects.create(owner=user, amount=Decimal(100), valid_from=date(2026, 1, 1))


@pytest.fixture
def task(user, customer, project):
    return Task.objects.create(
        owner=user, number="T-0001", customer=customer, project=project, title="Mail setup"
    )


def _complete(client, task, **data):
    return client.patch(f"/api/v1/tasks/{task.id}/", {"status": "done", **data}, format="json")


def _fixed(client, task, hours="3", on="2026-09-10"):
    r = _complete(client, task, billing="fixed", fixed_hours=hours, completed_on=on)
    assert r.status_code == 200, r.json()
    return r.json()


def _payload(customer, *tasks, **extra):
    return {"customer_id": str(customer.id), "entry_ids": [], "tasks": list(tasks), **extra}


def _billable(client, customer, **params):
    query = "&".join(f"{k}={v}" for k, v in {"customer": customer.id, **params}.items())
    r = client.get(f"/api/v1/tasks/billable/?{query}")
    assert r.status_code == 200, r.json()
    return [t["id"] for t in r.json()]


@pytest.mark.django_db
def test_fixed_hours_bill_one_line_at_the_rate_of_the_day(client, user, customer, task, rate):
    HourlyRate.objects.create(owner=user, amount=Decimal(120), valid_from=date(2026, 10, 1))
    done = _fixed(client, task)
    assert (done["status"], done["billing"], done["fixed_hours"]) == ("done", "fixed", "3.00")
    assert (done["completed_on"], done["billing_status"]) == ("2026-09-10", "open")

    r = client.post(
        "/api/v1/invoices/consolidate_preview/",
        _payload(customer, {"task_id": str(task.id)}),
        format="json",
    )
    assert r.status_code == 200, r.json()
    [line] = r.json()["lines"]
    assert line["description"] == "T-0001 Mail setup"
    assert (line["quantity"], line["unit"], line["unit_price"]) == ("3.00", "hours", "100.00")
    assert (line["key"], line["task_id"]) == (f"task:{task.id}", str(task.id))
    assert r.json()["subtotal"] == "300.00"


@pytest.mark.django_db
def test_completing_checks_what_is_billed(client, user, customer, task, make_entry):
    assert _complete(client, task, billing="fixed").status_code == 400
    assert _complete(client, task, billing="entries").status_code == 400
    loose = Task.objects.create(owner=user, title="Internal")
    assert _complete(client, loose, billing="fixed", fixed_hours="1").status_code == 400

    plain = _complete(client, loose)
    assert plain.status_code == 200
    assert (plain.json()["status"], plain.json()["billing_status"]) == ("done", "none")

    make_entry(task=task)
    by_entries = _complete(client, task, billing="entries").json()
    assert (by_entries["logged_minutes"], by_entries["billing_status"]) == (120, "open")


@pytest.mark.django_db
def test_without_a_rate_the_line_is_refused(client, customer, task):
    _fixed(client, task)
    r = client.post(
        "/api/v1/invoices/consolidate_preview/",
        _payload(customer, {"task_id": str(task.id)}),
        format="json",
    )
    assert r.status_code == 400


@pytest.mark.django_db
def test_fixed_hours_replace_the_tasks_entries(client, customer, task, rate, make_entry):
    linked = make_entry(task=task)
    other = make_entry(d=date(2026, 9, 2))
    body = {"customer_id": str(customer.id)}
    lines = client.post("/api/v1/invoices/consolidate_preview/", body, format="json").json()
    assert sorted(i for line in lines["lines"] for i in line["entry_ids"]) == sorted(
        [str(linked.id), str(other.id)]
    )

    _fixed(client, task)
    lines = client.post("/api/v1/invoices/consolidate_preview/", body, format="json").json()
    assert [line["entry_ids"] for line in lines["lines"]] == [[str(other.id)]]

    # Reopened, the billing stays planned and the entries still don't bill.
    r = client.patch(f"/api/v1/tasks/{task.id}/", {"status": "open"}, format="json")
    assert (r.json()["billing"], r.json()["billing_status"]) == ("fixed", "none")
    lines = client.post("/api/v1/invoices/consolidate_preview/", body, format="json").json()
    assert len(lines["lines"]) == 1
    # Without fixed hours they bill again.
    client.patch(f"/api/v1/tasks/{task.id}/", {"billing": "none"}, format="json")
    lines = client.post("/api/v1/invoices/consolidate_preview/", body, format="json").json()
    assert len(lines["lines"]) == 2


@pytest.mark.django_db
def test_billing_links_the_task_and_deleting_the_line_releases_it(client, customer, task, rate):
    _fixed(client, task)
    assert _billable(client, customer) == [str(task.id)]
    assert _billable(client, customer, date_from="2026-09-11") == []
    r = client.post(
        "/api/v1/invoices/consolidate/",
        _payload(customer, {"task_id": str(task.id)}),
        format="json",
    )
    assert r.status_code == 201, r.json()
    invoice = Invoice.objects.get(pk=r.json()["id"])
    assert invoice.subtotal == Decimal(300)
    billed = client.get(f"/api/v1/tasks/{task.id}/").json()
    assert (billed["invoice_number"], billed["billing_status"]) == (invoice.number, "invoiced")
    assert _billable(client, customer) == []
    assert _billable(client, customer, invoice=invoice.id) == [str(task.id)]

    # On an invoice it can't be billed again, reopened or completed differently.
    again = client.post(
        "/api/v1/invoices/consolidate_preview/",
        _payload(customer, {"task_id": str(task.id)}),
        format="json",
    )
    assert again.status_code == 400
    assert (
        client.patch(f"/api/v1/tasks/{task.id}/", {"status": "open"}, format="json").status_code
        == 400
    )
    assert _complete(client, task, billing="none").status_code == 400

    item = invoice.items.get()
    assert client.delete(f"/api/v1/invoice-items/{item.id}/").status_code == 204
    task.refresh_from_db()
    assert task.invoice is None
    assert _billable(client, customer) == [str(task.id)]


@pytest.mark.django_db
def test_reports_list_the_fixed_hours(client, customer, task, rate, make_entry):
    from core.services.activity_report import activity_report_context
    from core.services.time_report import time_report_context

    make_entry()
    task.description = "- Postfächer **umgezogen**"
    task.save()
    _fixed(client, task, hours="1.5")
    body = {"customer_id": str(customer.id), "tasks": [{"task_id": str(task.id)}]}
    r = client.post("/api/v1/invoices/consolidate/", body, format="json")
    invoice = Invoice.objects.get(pk=r.json()["id"])

    context = time_report_context(invoice)
    by_entries, by_task = context["lines"]
    assert (by_entries["duration"], by_task["duration"], context["total"]) == (
        "2:00 h",
        "1:30 h",
        "3:30 h",
    )
    [row] = by_task["entries"]
    assert (row["date"], row["start"], row["description"]) == (
        date(2026, 9, 10),
        None,
        "Mail setup",
    )
    report = activity_report_context(invoice)["lines"][1]["entries"][0]["report_html"]
    assert "<strong>umgezogen</strong>" in report
    for name in ("time-report", "activity-report"):
        pdf = client.get(f"/api/v1/invoices/{invoice.id}/{name}/")
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF")


@pytest.mark.django_db
def test_an_invoice_of_tasks_only_has_a_time_report(client, customer, task, rate):
    _fixed(client, task)
    r = client.post(
        "/api/v1/invoices/consolidate/",
        _payload(customer, {"task_id": str(task.id)}),
        format="json",
    )
    assert r.json()["has_time_entries"] is True
    assert client.get("/api/v1/invoices/").json()["results"][0]["has_time_entries"] is True


@pytest.mark.django_db
def test_draft_keeps_its_tasks_and_releases_dropped_ones(client, user, customer, task, rate):
    second = Task.objects.create(owner=user, customer=customer, title="Backup check")
    _fixed(client, task)
    _fixed(client, second, hours="1.5", on="2026-09-12")
    specs = [{"task_id": str(task.id), "description": "Mail"}, {"task_id": str(second.id)}]
    r = client.post("/api/v1/invoices/consolidate/", _payload(customer, *specs), format="json")
    invoice_id = r.json()["id"]
    state = client.get(f"/api/v1/invoices/{invoice_id}/draft/").json()
    assert [t["id"] for t in state["tasks"]] == [str(task.id), str(second.id)]
    assert state["task_texts"] == {f"task:{task.id}": "Mail"}

    r = client.put(
        f"/api/v1/invoices/{invoice_id}/draft/", _payload(customer, specs[1]), format="json"
    )
    assert r.status_code == 200, r.json()
    task.refresh_from_db()
    second.refresh_from_db()
    assert task.invoice is None
    assert str(second.invoice_id) == invoice_id
    assert r.json()["subtotal"] == "150.00"


@pytest.mark.django_db
def test_entries_carry_their_task_and_status_follows_them(client, customer, task, rate, make_entry):
    entry = make_entry()
    r = client.patch(f"/api/v1/time-tracking/{entry.id}/", {"task": str(task.id)}, format="json")
    assert r.status_code == 200, r.json()
    assert (r.json()["task_number"], r.json()["task_title"]) == ("T-0001", "Mail setup")
    listed = client.get(f"/api/v1/time-tracking/?task={task.id}").json()["results"]
    assert [e["id"] for e in listed] == [str(entry.id)]

    assert _complete(client, task, billing="entries").json()["billing_status"] == "open"
    r = client.post(
        "/api/v1/invoices/consolidate/", {"customer_id": str(customer.id)}, format="json"
    )
    assert r.status_code == 201, r.json()
    assert client.get(f"/api/v1/tasks/{task.id}/").json()["billing_status"] == "invoiced"
    # Fixed hours on top of invoiced entries would bill the work twice.
    assert _complete(client, task, billing="fixed", fixed_hours="2").status_code == 400


@pytest.mark.django_db
def test_a_task_of_another_customer_is_refused_on_an_entry(client, user, task, make_entry):
    from core.models import Customer

    other = Customer.objects.create(owner=user, name="Other AG")
    entry = make_entry(customer=other, project=None)
    r = client.patch(f"/api/v1/time-tracking/{entry.id}/", {"task": str(task.id)}, format="json")
    assert r.status_code == 400


@pytest.mark.django_db
def test_a_finished_task_stays_as_it_is_until_reopened(client, customer, task, rate):
    _fixed(client, task)
    url = f"/api/v1/tasks/{task.id}/"
    r = client.patch(url, {"title": "Other"}, format="json")
    assert r.status_code == 400
    assert "detail" in r.json()
    # Saved unchanged, or reopened and edited in one go.
    assert client.put(url, client.get(url).json(), format="json").status_code == 200
    r = client.patch(url, {"status": "open", "title": "Other"}, format="json")
    assert (r.status_code, r.json()["title"]) == (200, "Other")

    _fixed(client, task)
    body = _payload(customer, {"task_id": str(task.id)})
    assert client.post("/api/v1/invoices/consolidate/", body, format="json").status_code == 201
    assert client.delete(url).status_code == 400


@pytest.mark.django_db
def test_tasks_link_to_a_parent_without_sharing_hours(client, user, customer, task, rate):
    parent = Task.objects.create(owner=user, number="T-0009", customer=customer, title="New PCs")
    url = f"/api/v1/tasks/{task.id}/"
    r = client.patch(url, {"parent": str(parent.id)}, format="json")
    assert (r.json()["parent_number"], r.json()["parent_title"]) == ("T-0009", "New PCs")
    listed = client.get(f"/api/v1/tasks/?parent={parent.id}").json()["results"]
    assert [t["id"] for t in listed] == [str(task.id)]

    # Not itself, and no circle.
    assert client.patch(url, {"parent": str(task.id)}, format="json").status_code == 400
    back = client.patch(f"/api/v1/tasks/{parent.id}/", {"parent": str(task.id)}, format="json")
    assert back.status_code == 400

    # Each task bills on its own; the link survives finishing and can still be changed.
    _fixed(client, task)
    assert _billable(client, customer) == [str(task.id)]
    assert client.get(f"/api/v1/tasks/{parent.id}/").json()["logged_minutes"] == 0
    assert client.patch(url, {"parent": None}, format="json").json()["parent"] is None


@pytest.mark.django_db
def test_the_form_sets_what_a_task_bills(client, customer, task, rate, make_entry):
    url = f"/api/v1/tasks/{task.id}/"
    # Planned on an open task, billed once it is done.
    r = client.patch(url, {"billing": "fixed", "fixed_hours": "2"}, format="json")
    assert (r.json()["fixed_hours"], r.json()["billing_status"]) == ("2.00", "none")
    assert client.patch(url, {"billing": "entries"}, format="json").json()["fixed_hours"] is None
    assert client.patch(url, {"billing": "fixed"}, format="json").status_code == 400
    # The completion day is kept as given; done without one, it is today.
    r = client.patch(url, {"completed_on": "2026-09-01"}, format="json")
    assert r.json()["completed_on"] == "2026-09-01"
    body = {"completed_on": None, "status": "done", "billing": "none"}
    r = client.patch(url, body, format="json")
    assert r.json()["completed_on"] is not None
    client.patch(url, {"status": "open"}, format="json")

    body = {"status": "done", "billing": "fixed", "fixed_hours": "3", "completed_on": "2026-09-10"}
    r = client.patch(url, body, format="json")
    assert (r.json()["completed_on"], r.json()["billing_status"]) == ("2026-09-10", "open")
    # Still changeable once done, until an invoice bills it.
    r = client.patch(url, {"fixed_hours": "4", "completed_on": "2026-09-11"}, format="json")
    assert (r.status_code, r.json()["fixed_hours"]) == (200, "4.00")
    assert client.patch(url, {"billing": "entries"}, format="json").status_code == 400
    make_entry(task=task)
    assert client.patch(url, {"billing": "entries"}, format="json").status_code == 200

    _fixed(client, task)
    body = _payload(customer, {"task_id": str(task.id)})
    assert client.post("/api/v1/invoices/consolidate/", body, format="json").status_code == 201
    assert client.patch(url, {"fixed_hours": "5"}, format="json").status_code == 400
    assert client.patch(url, {"status": "open"}, format="json").status_code == 400


@pytest.mark.django_db
def test_done_through_the_plain_api_bills_nothing(client, customer):
    r = client.post(
        "/api/v1/tasks/",
        {"title": "Call", "customer": str(customer.id), "status": "done"},
        format="json",
    )
    assert r.status_code == 201, r.json()
    assert r.json()["billing"] == "none"
    assert r.json()["completed_on"] is not None
    created = client.post("/api/v1/tasks/", {"title": "Later"}, format="json").json()
    r = client.patch(f"/api/v1/tasks/{created['id']}/", {"status": "done"}, format="json")
    assert r.json()["completed_on"] is not None
    assert r.json()["logged_minutes"] == 0
