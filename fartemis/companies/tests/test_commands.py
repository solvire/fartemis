"""Functional tests for the companies management commands.

Covers ``research_company`` and ``research_career_page``: argument handling,
company selection, and the resulting ``CompanyProfile`` DB state. The LLM
client, controller, and page discovery are mocked at the command boundary;
the database is real.
"""

from __future__ import annotations

from io import StringIO
from unittest.mock import MagicMock

import pytest
from django.core.management import call_command

from fartemis.companies.management.commands import research_career_page as career_cmd
from fartemis.companies.management.commands import research_company as company_cmd
from fartemis.companies.models import CompanyProfile
from fartemis.companies.tests.factories import CompanyProfileFactory

pytestmark = pytest.mark.django_db


class _FakeLLMClient:
    def __init__(self, model="deepseek-test-model"):
        self.model = model

    def get_model(self):
        return self.model


def _patch_research_company_command(monkeypatch):
    """Stub the LLM/client wiring and return the fake controller instance."""
    monkeypatch.setattr(
        company_cmd,
        "LLMClientFactory",
        MagicMock(create=MagicMock(return_value=_FakeLLMClient())),
    )
    monkeypatch.setattr(company_cmd, "init_chat_model", MagicMock(return_value=MagicMock()))
    fake_controller = MagicMock()
    fake_controller.research_company.side_effect = lambda cid: CompanyProfile.objects.get(id=cid)
    monkeypatch.setattr(
        company_cmd, "CompanyResearchController", MagicMock(return_value=fake_controller)
    )
    return fake_controller


def test_research_company_single(monkeypatch):
    company = CompanyProfileFactory(name="Acme Corporation")
    fake_controller = _patch_research_company_command(monkeypatch)
    out = StringIO()

    call_command("research_company", company_id=company.id, stdout=out)

    fake_controller.research_company.assert_called_once_with(company.id)
    assert "Acme Corporation" in out.getvalue()
    assert "Successfully updated company profile for Acme Corporation" in out.getvalue()


def test_research_company_batch(monkeypatch):
    CompanyProfileFactory(name="Acme Corporation")
    CompanyProfileFactory(name="Globex")
    fake_controller = _patch_research_company_command(monkeypatch)
    out = StringIO()

    call_command("research_company", batch_size=2, stdout=out)

    assert fake_controller.research_company.call_count == 2


def test_research_company_missing_company(monkeypatch):
    _patch_research_company_command(monkeypatch)
    err = StringIO()

    call_command("research_company", company_id=999999, stdout=StringIO(), stderr=err)

    assert "not found" in err.getvalue()


def _patch_career_command(monkeypatch):
    fake_controller = MagicMock()
    monkeypatch.setattr(
        career_cmd, "CompanyResearchController", MagicMock(return_value=fake_controller)
    )
    return fake_controller


def test_research_career_page_updates_company(monkeypatch):
    company = CompanyProfileFactory(name="Acme Corporation", careers_page_url=None)
    fake_controller = _patch_career_command(monkeypatch)
    fake_controller._find_careers_page.return_value = "https://acme.com/careers/jobs"
    out = StringIO()

    call_command("research_career_page", company_id=company.id, stdout=out)

    company.refresh_from_db()
    assert company.careers_page_url == "https://acme.com/careers/jobs"
    assert "Updated careers page for Acme Corporation" in out.getvalue()


def test_research_career_page_skips_existing(monkeypatch):
    company = CompanyProfileFactory(name="Acme Corporation", careers_page_url="https://acme.com/careers")
    fake_controller = _patch_career_command(monkeypatch)
    out = StringIO()

    call_command("research_career_page", company_id=company.id, stdout=out)

    fake_controller._find_careers_page.assert_not_called()
    assert "already has careers page" in out.getvalue()


def test_research_career_page_reports_not_found_page(monkeypatch):
    company = CompanyProfileFactory(name="Acme Corporation", careers_page_url=None)
    fake_controller = _patch_career_command(monkeypatch)
    fake_controller._find_careers_page.return_value = None
    out = StringIO()

    call_command("research_career_page", company_id=company.id, stdout=out)

    company.refresh_from_db()
    assert company.careers_page_url is None
    assert "Could not find careers page" in out.getvalue()


def test_research_career_page_missing_company(monkeypatch):
    _patch_career_command(monkeypatch)
    err = StringIO()

    call_command("research_career_page", company_id=999999, stdout=StringIO(), stderr=err)

    assert "not found" in err.getvalue()


def test_research_career_page_batch(monkeypatch):
    company = CompanyProfileFactory(name="Acme Corporation", careers_page_url=None)
    fake_controller = _patch_career_command(monkeypatch)
    fake_controller._find_careers_page.return_value = "https://acme.com/careers/jobs"
    out = StringIO()

    call_command("research_career_page", batch_size=10, stdout=out)

    company.refresh_from_db()
    assert company.careers_page_url == "https://acme.com/careers/jobs"
    assert "Processed" in out.getvalue()


def test_research_career_page_force_refreshes_existing(monkeypatch):
    company = CompanyProfileFactory(name="Acme Corporation", careers_page_url="https://old.example.com/jobs")
    fake_controller = _patch_career_command(monkeypatch)
    fake_controller._find_careers_page.return_value = "https://acme.com/careers/jobs"
    out = StringIO()

    call_command("research_career_page", company_id=company.id, force=True, stdout=out)

    company.refresh_from_db()
    assert company.careers_page_url == "https://acme.com/careers/jobs"
