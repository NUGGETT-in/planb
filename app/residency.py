"""
where the database physically is, checked before we ever connect to it.

`06-technical-annex.md` locks hosting to AWS ap-south-1, single region, from
day one: aligned with india's data protection law, and required outright by
regulation for payment-system-operator customers. that decision is cheap now
and expensive to unpick later, which is exactly the kind of decision that
gets quietly broken by a five-minute setup step. it already was: the first
hosted supabase project was created in ap-southeast-1 (singapore) because
that is what the dashboard offered first, and nothing in the codebase
noticed.

so the rule stops living in a document and starts living here. every process
that opens a pool passes its connection string through `check_residency`
first, and a non-india host stops the process instead of accepting rows.

three outcomes, and the middle one matters most:

- a local database (localhost, docker) is fine. residency is about where
  customer data rests, and nothing on a developer's laptop is customer data.
- a remote host whose region we cannot read is refused, not waved through.
  "never silently pass" is a hard line for verdicts and it applies at least
  as much here: a database we cannot place is not a database we can promise
  a customer about. supabase's direct-connection endpoint
  (`db.<ref>.supabase.co`) hides the region, which is one more reason the
  session pooler host is the one to use.
- a remote host in the wrong region is refused with the region named.

there is a deliberate escape hatch, `PLANB_ALLOW_NON_INDIA_DB`, whose value
must be a reason rather than a `1`. it exists because a scratch project in
the wrong region is a perfectly reasonable thing to develop against, and a
guard with no way past it gets deleted rather than respected. it announces
itself on every start, so it cannot become the quiet default.
"""

import os
import re
import warnings
from urllib.parse import urlsplit

REQUIRED_REGION = "ap-south-1"

# hostnames that mean "this database is on the machine doing the asking".
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0",
               "host.docker.internal", "db", "postgres", "supabase_db"}

# supabase's session/transaction pooler: `aws-0-ap-south-1.pooler.supabase.com`.
# the region is right there in the host, which is the only reason this check
# can be honest without calling an api.
_POOLER = re.compile(r"^aws-\d+-([a-z]{2}-[a-z]+-\d)\.pooler\.supabase\.(com|co)$")

# a bare aws rds/aurora style host: `<name>.<id>.ap-south-1.rds.amazonaws.com`.
_AWS_HOST = re.compile(r"\.([a-z]{2}-[a-z]+-\d)\.(rds\.)?amazonaws\.com$")


class ResidencyError(RuntimeError):
    """raised when the configured database is not somewhere we may keep data."""


def host_of(database_url: str) -> str:
    """the hostname in a connection string, lowercased, or '' if unreadable."""
    try:
        return (urlsplit(database_url).hostname or "").lower()
    except ValueError:
        return ""


def is_local(host: str) -> bool:
    return host in LOCAL_HOSTS or host.endswith(".local")


def region_of(host: str) -> str | None:
    """the aws region a host is in, or None when the host does not say.

    None is a real answer here, not a failure: it means "this is remote and
    we cannot tell", which the caller must treat as refusal rather than
    permission.
    """
    if not host or is_local(host):
        return None
    pooler = _POOLER.match(host)
    if pooler:
        return pooler.group(1)
    aws = _AWS_HOST.search(host)
    if aws:
        return aws.group(1)
    return None


def describe(database_url: str) -> str:
    """a one-line, printable account of where this database is. no credentials."""
    host = host_of(database_url)
    if not host:
        return "no database configured"
    if is_local(host):
        return f"{host} (local, residency does not apply)"
    region = region_of(host)
    if region is None:
        return f"{host} (region not readable from the host)"
    return f"{host} ({region})"


def check_residency(database_url: str, *, override: str | None = None) -> str:
    """raise unless this database may hold customer data. returns the region.

    `override` is the reason string from PLANB_ALLOW_NON_INDIA_DB, read here
    rather than by the caller so that tests can drive it directly.
    """
    host = host_of(database_url)
    if not host:
        raise ResidencyError("DATABASE_URL is not set - copy .env.example to .env")

    if is_local(host):
        return "local"

    region = region_of(host)
    if region == REQUIRED_REGION:
        return region

    if region is None:
        problem = (
            f"cannot tell which region {host} is in, so waffled will not put data in it.\n"
            "  supabase's direct-connection endpoint (db.<ref>.supabase.co) does not name\n"
            "  its region. use the session pooler host instead\n"
            "  (aws-0-ap-south-1.pooler.supabase.com:5432, username postgres.<ref>),\n"
            "  which names the region and is also the only endpoint that works from an\n"
            "  ipv4-only machine."
        )
    else:
        problem = (
            f"{host} is in {region}. hosting is locked to {REQUIRED_REGION} (mumbai)\n"
            "  by 06-technical-annex.md: india's data protection law, and a hard\n"
            "  requirement for payment-system-operator customers. supabase cannot move a\n"
            "  project between regions - a project in the right region has to be created\n"
            "  and scripts/setup_supabase.py re-run against it."
        )

    if override:
        warnings.warn(
            f"database residency override in force: {override}\n"
            f"  {problem}\n"
            "  this is fine for a scratch project. no customer data may go in it.",
            stacklevel=2,
        )
        return region or "unknown"

    raise ResidencyError(
        problem + "\n"
        "  if this is a scratch database with no customer data in it, set\n"
        "  PLANB_ALLOW_NON_INDIA_DB to the reason (not to 1), for example:\n"
        '  PLANB_ALLOW_NON_INDIA_DB="dev project, singapore, throwaway data"'
    )


def check_configured_database(database_url: str) -> str:
    """the form the app calls: reads the override out of the environment."""
    return check_residency(database_url,
                           override=os.environ.get("PLANB_ALLOW_NON_INDIA_DB", "").strip())
