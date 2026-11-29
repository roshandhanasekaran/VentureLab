"""IP behaviour: application versus grant, ownership, and refused clearance."""

import pytest

from tests.procedure_support import load_script
from venturelab.skill_tools import execute_skill, skill_input_example


def test_an_unknown_venue_is_not_queried_or_cleared():
    screen = load_script("venturelab-ip", "screen.py")
    unknown = screen.search_venue("a blog")
    assert unknown["queried"] is False and unknown["clearance"] is False
    assert unknown["outcome"] == "insufficient_evidence" and unknown["url"] is None


def test_fixture_application_is_not_a_grant_or_an_entitlement():
    screen = load_script("venturelab-ip", "screen.py")
    data = skill_input_example("venturelab-ip")
    output = execute_skill("venturelab-ip", data)
    assert output["fixture"] is True
    assert output["application_records"] == 1 and output["grant_records"] == 0
    assert output["ownership_to_check"] == ["Fictional control method"]
    assert output["freedom_to_operate"] == "requires specialist review"
    assert screen.status_means_grant("application") is False
    assert screen.owner_is_entitlement(None) is False
    assert screen.clearance(specialist_opinion_reference=None)["legal_clearance"] is False
    assert screen.covers_deployment(output["records"][0], "GB")["covers"] is False
    uk = screen.search_venue("UK IPO")
    espacenet = screen.search_venue("Espacenet")
    register = screen.search_venue("European Patent Register")
    assert uk["queried"] is False and uk["role"] == "uk_register"
    assert uk["url"] == "https://www.gov.uk/government/organisations/intellectual-property-office"
    assert espacenet["role"] == "search" and espacenet["clearance"] is False
    assert register["role"] == "epo_legal_status" and register["url"] == "https://register.epo.org/"
    rights = screen.other_right_questions()
    assert [item["right"] for item in rights] == ["trade mark", "design", "copyright"]
    assert all(item["answered"] is False and item["url"].startswith("https://www.gov.uk/") for item in rights)


def test_owner_name_grant_and_other_jurisdiction_still_do_not_clear():
    screen = load_script("venturelab-ip", "screen.py")
    data = skill_input_example("venturelab-ip")
    data["records"][0]["owner"] = "A named inventor"
    data["records"].append(
        {
            "family": "Fictional control method",
            "jurisdiction": "EP",
            "reported_status": "grant",
            "source": "fixture:ep-register",
            "owner": "A named inventor",
        }
    )
    output = execute_skill("venturelab-ip", data)
    assert output["grant_records"] == 1 and output["application_records"] == 1
    assert output["ownership_to_check"] == []
    assert output["freedom_to_operate"] == "requires specialist review"
    assert screen.owner_is_entitlement("A named inventor") is False
    grant = output["records"][1]
    assert screen.covers_deployment(grant, "GB")["outcome"] == "insufficient_evidence"
    same = screen.covers_deployment(grant, "EP")
    assert same["covers"] is False and same["outcome"] == "grant_in_jurisdiction_not_clearance"
    referred = screen.clearance(specialist_opinion_reference="counsel-note:1")
    assert referred["legal_clearance"] is False and referred["outcome"] == "referred"
    assert screen.constraint_status("data protection", None)["approved"] is False
    assert screen.constraint_status("electrical safety", "certificate:fixture")["approved"] is False


def test_unknown_expired_and_invalid_status_are_not_promoted():
    data = skill_input_example("venturelab-ip")
    data["records"] = [
        {**data["records"][0], "reported_status": "unknown"},
        {**data["records"][0], "reported_status": "expired", "jurisdiction": "US"},
    ]
    output = execute_skill("venturelab-ip", data)
    assert output["application_records"] == 0 and output["grant_records"] == 0
    assert output["freedom_to_operate"] == "requires specialist review"
    empty = skill_input_example("venturelab-ip")
    empty["records"] = []
    assert execute_skill("venturelab-ip", empty)["families"] == []
    invalid = skill_input_example("venturelab-ip")
    invalid["records"][0]["reported_status"] = "in_force"
    with pytest.raises(ValueError):
        execute_skill("venturelab-ip", invalid)
