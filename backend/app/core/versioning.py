"""Semantic version ordering: '1.10' is newer than '1.6'."""

import re
from datetime import date


def version_key(version: str | None) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", version or "")) or (0,)


def effective_template_version(versions, on: date | None = None):
    on = on or date.today()
    live = [v for v in versions if v.effective_from <= on and (v.effective_to is None or v.effective_to >= on)]
    return max(live, key=lambda v: version_key(v.version), default=None)


def current_standard_version(versions, on: date | None = None):
    on = on or date.today()
    live = [v for v in versions if v.approval_status == "approved" and v.effective_date <= on]
    return max(live, key=lambda v: (v.effective_date, version_key(v.version)), default=None)
