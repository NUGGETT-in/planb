"""
the ap-south-1 lock, checked as code rather than remembered as a document.

these tests need no database: they read connection strings, which is the
whole point - the guard has to fire before anything connects.
"""

import warnings

import pytest

from app.residency import (ResidencyError, check_residency, describe, host_of,
                           is_local, region_of)

MUMBAI = "postgresql://postgres.abc:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
SINGAPORE = "postgresql://postgres.abc:pw@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
DIRECT = "postgresql://postgres:pw@db.vmtsefebmnxfelrbhevv.supabase.co:5432/postgres"
LOCAL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"


def test_the_mumbai_pooler_is_accepted():
    assert check_residency(MUMBAI) == "ap-south-1"


def test_a_local_database_is_not_a_residency_question():
    assert check_residency(LOCAL) == "local"
    assert is_local(host_of("postgresql://u:p@localhost:5432/postgres"))


def test_singapore_is_refused_and_the_region_is_named():
    with pytest.raises(ResidencyError) as raised:
        check_residency(SINGAPORE)
    message = str(raised.value)
    assert "ap-southeast-1" in message
    assert "ap-south-1" in message
    # the fix has to be in the error, not in someone's memory of a meeting.
    assert "setup_supabase.py" in message


def test_a_remote_host_whose_region_we_cannot_read_is_refused():
    """never silently pass: an unplaceable database is refused, not assumed."""
    with pytest.raises(ResidencyError) as raised:
        check_residency(DIRECT)
    assert "cannot tell which region" in str(raised.value)
    assert "session pooler" in str(raised.value)


def test_an_unset_url_says_what_to_do():
    with pytest.raises(ResidencyError) as raised:
        check_residency("")
    assert ".env" in str(raised.value)


def test_the_override_lets_a_scratch_project_through_but_says_so_out_loud():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert check_residency(SINGAPORE, override="dev project, throwaway data") == "ap-southeast-1"
    assert len(caught) == 1
    assert "dev project, throwaway data" in str(caught[0].message)
    assert "no customer data" in str(caught[0].message)


def test_an_empty_override_is_not_an_override():
    for value in ("", None, "   ".strip()):
        with pytest.raises(ResidencyError):
            check_residency(SINGAPORE, override=value)


def test_regions_are_read_from_pooler_and_aws_hosts():
    assert region_of("aws-1-ap-south-1.pooler.supabase.com") == "ap-south-1"
    assert region_of("planb.cluster-cxyz.ap-south-1.rds.amazonaws.com") == "ap-south-1"
    assert region_of("db.vmtsefebmnxfelrbhevv.supabase.co") is None
    assert region_of("localhost") is None


def test_describe_never_prints_the_password():
    for url in (MUMBAI, SINGAPORE, DIRECT, LOCAL):
        assert "pw" not in describe(url)
        assert "postgres:" not in describe(url)
