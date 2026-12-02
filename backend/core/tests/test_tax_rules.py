from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from core.models import Invoice, TaxRule
from core.services.erechnung import build_xrechnung_xml
from core.services.sample_invoice import sample_template_context
from core.services.tax import changed_tax, tax_fields
from core.services.user_setup import set_up_user

SECTION_19 = "Gemäß § 19 UStG wird keine Umsatzsteuer berechnet."


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def consolidate_body(customer, **extra):
    return {
        "customer_id": str(customer.id),
        "extra_lines": [
            {"description": "Service", "quantity": "1", "unit": "flat", "unit_price": "100"}
        ],
        **extra,
    }


@pytest.mark.django_db
def test_new_users_start_with_standard_taxation_and_small_business():
    user = User.objects.create_user("bob", password="testpass123")
    set_up_user(user)
    rules = [(r.name, r.category, r.rate, r.note, r.is_default) for r in TaxRule.objects.all()]
    assert rules == [
        ("Regelbesteuerung", "S", Decimal("19.00"), "", True),
        ("Kleinunternehmer", "E", Decimal("0.00"), SECTION_19, False),
    ]
    set_up_user(user)  # once only
    assert TaxRule.objects.filter(owner=user).count() == 2


@pytest.mark.django_db
def test_rules_keep_rates_consistent_and_one_default(api, user):
    r = api.post("/api/v1/tax-rules/", {"name": "Normal", "category": "S", "rate": "0"})
    assert r.status_code == 400
    assert "rate" in r.json()

    r = api.post(
        "/api/v1/tax-rules/",
        {"name": "Reverse", "category": "AE", "rate": "19", "note": "RC", "is_default": True},
    )
    assert r.status_code == 201
    assert r.json()["rate"] == "0.00"
    defaults = TaxRule.objects.filter(owner=user, is_default=True)
    assert [rule.name for rule in defaults] == ["Reverse"]

    standard = TaxRule.objects.get(owner=user, category="S")
    r = api.patch(f"/api/v1/tax-rules/{standard.id}/", {"is_default": True})
    assert r.status_code == 200
    assert [rule.name for rule in defaults.all()] == ["Regelbesteuerung"]


@pytest.mark.django_db
def test_others_rules_are_not_visible(api):
    other = User.objects.create_user("eve", password="testpass123")
    set_up_user(other)
    names = [rule["name"] for rule in api.get("/api/v1/tax-rules/").json()["results"]]
    assert len(names) == 2


@pytest.mark.django_db
def test_invoices_copy_the_default_rule(api, customer, small_business):
    r = api.post("/api/v1/invoices/consolidate/", consolidate_body(customer), format="json")
    assert r.status_code == 201
    data = r.json()
    assert (data["tax_rule"], data["tax_category"], data["tax_note"]) == (
        str(small_business.id),
        "E",
        SECTION_19,
    )
    assert (data["vat_rate"], data["total"]) == ("0.00", "100.00")

    # Later changes to the rule leave the invoice as it is.
    small_business.note = "Anders"
    small_business.save()
    assert Invoice.objects.get(pk=data["id"]).tax_note == SECTION_19


@pytest.mark.django_db
def test_a_chosen_rule_and_rate(api, user, customer, small_business):
    standard = TaxRule.objects.get(owner=user, category="S")
    body = consolidate_body(customer, tax_rule_id=str(standard.id), vat_rate="7")
    r = api.post("/api/v1/invoices/consolidate/", body, format="json")
    assert (r.json()["tax_category"], r.json()["vat_rate"]) == ("S", "7.00")

    preview = api.post("/api/v1/invoices/consolidate_preview/", consolidate_body(customer))
    assert preview.json()["vat_rate"] == "0.00"  # the default: small business

    body = consolidate_body(customer, tax_rule_id="00000000-0000-0000-0000-000000000000")
    assert api.post("/api/v1/invoices/consolidate/", body, format="json").status_code == 400


@pytest.mark.django_db
def test_drafts_take_a_new_rule_or_keep_theirs(api, user, customer, small_business):
    invoice_id = api.post(
        "/api/v1/invoices/consolidate/", consolidate_body(customer), format="json"
    ).json()["id"]
    url = f"/api/v1/invoices/{invoice_id}/draft/"

    # A rate alone keeps the exemption.
    assert api.put(url, consolidate_body(customer, vat_rate="19"), format="json").json()[
        "vat_rate"
    ] == ("0.00")

    standard = TaxRule.objects.get(owner=user, category="S")
    data = api.put(
        url, consolidate_body(customer, tax_rule_id=str(standard.id)), format="json"
    ).json()
    assert (data["tax_category"], data["tax_note"], data["vat_rate"]) == ("S", "", "19.00")


@pytest.mark.django_db
def test_invoices_created_directly_get_the_rule(api, user, customer, small_business):
    r = api.post(
        "/api/v1/invoices/",
        {"customer": str(customer.id), "issue_date": "2026-11-02", "vat_rate": "19"},
    )
    assert r.status_code == 201
    assert (r.json()["tax_category"], r.json()["vat_rate"]) == ("E", "0.00")

    standard = TaxRule.objects.get(owner=user, category="S")
    r = api.patch(f"/api/v1/invoices/{r.json()['id']}/", {"tax_rule": str(standard.id)})
    assert (r.json()["tax_category"], r.json()["vat_rate"]) == ("S", "19.00")


def test_tax_fields_without_a_rule_fall_back_to_the_standard_rate():
    assert tax_fields(None) == {
        "tax_rule": None,
        "tax_category": "S",
        "tax_note": "",
        "vat_rate": Decimal(19),
    }
    invoice = Invoice(tax_category="E")
    assert changed_tax(invoice, rule=None, rule_given=False, vat_rate=None) == {}


@pytest.mark.django_db
def test_the_old_vat_switch_still_answers_for_templates(user, small_business):
    company = user.company_settings
    assert (company.vat_enabled, company.default_vat_rate) == (False, Decimal(0))
    TaxRule.objects.filter(owner=user).delete()
    assert (company.vat_enabled, company.default_vat_rate) == (True, Decimal(19))


@pytest.mark.django_db
def test_the_designer_sample_is_taxed_by_the_default_rule(user, small_business):
    invoice = sample_template_context(user)["invoice"]
    assert (invoice.vat_rate, invoice.vat_amount, invoice.tax_note) == (
        Decimal(0),
        Decimal(0),
        SECTION_19,
    )


@pytest.mark.django_db
def test_e_invoices_of_small_businesses_are_exempt(api, user, customer, small_business):
    company = user.company_settings
    company.vat_id = ""
    company.tax_id = "12/345/67890"
    company.save()
    invoice_id = api.post(
        "/api/v1/invoices/consolidate/", consolidate_body(customer), format="json"
    ).json()["id"]
    xml = build_xrechnung_xml(Invoice.objects.get(pk=invoice_id)).decode()
    assert "<ram:CategoryCode>E</ram:CategoryCode>" in xml
    assert "<ram:CategoryCode>S</ram:CategoryCode>" not in xml
    assert f"<ram:ExemptionReason>{SECTION_19}</ram:ExemptionReason>" in xml
    assert '<ram:ID schemeID="FC">12/345/67890</ram:ID>' in xml


@pytest.mark.django_db
def test_e_invoices_not_subject_to_vat_leave_out_the_vat_id(api, user, customer):
    rule = TaxRule.objects.create(owner=user, name="Drittland", category="O", note="")
    body = consolidate_body(customer, tax_rule_id=str(rule.id))
    invoice_id = api.post("/api/v1/invoices/consolidate/", body, format="json").json()["id"]
    xml = build_xrechnung_xml(Invoice.objects.get(pk=invoice_id)).decode()
    assert 'schemeID="VA"' not in xml
    assert "<ram:ExemptionReason>Not subject to VAT</ram:ExemptionReason>" in xml


@pytest.mark.django_db
def test_the_default_template_shows_the_note_and_no_net_amount(api, customer, small_business):
    from core.services.pdf import render_invoice_html

    invoice_id = api.post(
        "/api/v1/invoices/consolidate/", consolidate_body(customer), format="json"
    ).json()["id"]
    html = render_invoice_html(Invoice.objects.get(pk=invoice_id))
    assert SECTION_19 in html
    assert "Nettobetrag" not in html
    assert "USt." not in html


@pytest.mark.django_db
def test_e_invoices_carry_the_buyers_vat_id(api, user, customer):
    customer.vat_id = "ATU12345678"
    customer.save()
    rule = TaxRule.objects.create(owner=user, name="Reverse", category="AE", note="RC")
    body = consolidate_body(customer, tax_rule_id=str(rule.id))
    invoice_id = api.post("/api/v1/invoices/consolidate/", body, format="json").json()["id"]
    xml = build_xrechnung_xml(Invoice.objects.get(pk=invoice_id)).decode()
    buyer = xml.split("<ram:BuyerTradeParty>")[1].split("</ram:BuyerTradeParty>")[0]
    assert '<ram:ID schemeID="VA">ATU12345678</ram:ID>' in buyer
    assert "<ram:CategoryCode>AE</ram:CategoryCode>" in xml


@pytest.mark.django_db
def test_reverse_charge_e_invoices_need_both_vat_ids(api, user, customer):
    from django.core.exceptions import ValidationError

    user.company_settings.vat_id = ""
    user.company_settings.tax_id = "12/345/67890"
    user.company_settings.save()
    rule = TaxRule.objects.create(owner=user, name="EU", category="K", note="Steuerfrei")
    body = consolidate_body(customer, tax_rule_id=str(rule.id))
    invoice_id = api.post("/api/v1/invoices/consolidate/", body, format="json").json()["id"]
    with pytest.raises(ValidationError) as error:
        build_xrechnung_xml(Invoice.objects.get(pk=invoice_id))
    assert "vat_id, customer.vat_id" in str(error.value)
