"""Service_List matching and the per-session list registry (live-activity-recorder, task 3.1).

A site matches only when it equals a Service_List domain exactly after case folding. A subdomain, a different suffix,
an added prefix, a wildcard, a path, a query or a scheme never matches. Entries are validated by the existing
``ServiceEntry`` pattern, so wildcard, path, query and scheme entries cannot be listed. A site that does not match
creates no record, no count and no log entry: the functions here return ``None`` and write nothing.
"""

from __future__ import annotations

import re

from annotation_autopsy.watch.formats import ServiceEntry, ServiceList
from annotation_autopsy.watch.observations import ObservationError, check_service_list

_CODE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def match_service(site: str, service_list: ServiceList) -> ServiceEntry | None:
    """Return the entry whose domain equals ``site`` exactly (case-folded), or ``None``."""
    if not isinstance(site, str):
        return None
    folded = site.casefold()
    for entry in service_list.entries:
        if entry.domain == folded:
            return entry
    return None


class ServiceRegistry:
    """The ``(list_version, list_sha256)`` pairs received through list updates for one Live_Session.

    Held in memory only. A service match naming a pair that was never registered is refused.
    """

    def __init__(self) -> None:
        self._pairs: set[tuple[str, str]] = set()

    def register(self, list_version: str, list_sha256: str) -> bool:
        """Register a pair. Return ``False`` and register nothing when either value has the wrong shape."""
        if not (isinstance(list_version, str) and isinstance(list_sha256, str)):
            return False
        if not (_CODE.match(list_version) and _SHA256.match(list_sha256)):
            return False
        self._pairs.add((list_version, list_sha256))
        return True

    def register_list(self, service_list: ServiceList) -> bool:
        """Register a full list after checking its fingerprint. Return ``False`` when the check fails."""
        try:
            check_service_list(service_list)
        except ObservationError:
            return False
        return self.register(service_list.list_version, service_list.list_sha256)

    def is_registered(self, list_version: str, list_sha256: str) -> bool:
        return (list_version, list_sha256) in self._pairs

    def __len__(self) -> int:
        return len(self._pairs)
