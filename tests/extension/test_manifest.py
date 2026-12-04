"""Manifest scan for the live recorder extension (Requirements 3.1 to 3.3, 3.7, 3.16)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extension" / "live-recorder"
FORBIDDEN_PERMISSIONS = {
    "clipboardRead",
    "clipboardWrite",
    "history",
    "cookies",
    "tabs",
    "activeTab",
    "webRequest",
    "webNavigation",
    "scripting",
    "debugger",
    "desktopCapture",
    "tabCapture",
    "pageCapture",
    "management",
    "downloads",
    "bookmarks",
    "topSites",
}
BROAD_HOSTS = {"<all_urls>", "*://*/*", "http://*/*", "https://*/*", "file:///*", "*://*/"}


def _manifest() -> dict[str, Any]:
    return json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))


def test_manifest_version_three() -> None:
    assert _manifest()["manifest_version"] == 3


def test_permissions_hold_no_sensitive_or_all_sites_entry() -> None:
    manifest = _manifest()
    permissions = set(manifest.get("permissions", []))
    assert not permissions & FORBIDDEN_PERMISSIONS
    assert permissions <= {"storage"}
    assert not permissions & BROAD_HOSTS
    assert "optional_permissions" not in manifest or not (
        set(manifest["optional_permissions"]) & (FORBIDDEN_PERMISSIONS | BROAD_HOSTS)
    )


def test_only_install_time_host_permission_is_the_app_address() -> None:
    hosts = _manifest().get("host_permissions", [])
    assert len(hosts) == 1
    assert hosts[0].startswith("http://127.0.0.1:")
    assert hosts[0] not in BROAD_HOSTS


def test_every_other_host_pattern_is_optional() -> None:
    manifest = _manifest()
    install_time = set(manifest.get("host_permissions", []))
    optional = manifest.get("optional_host_permissions", [])
    assert optional, "other host patterns are declared as optional"
    assert not install_time & set(optional)
    assert "<all_urls>" not in optional


def test_content_script_matches_only_the_practice_page() -> None:
    scripts = _manifest()["content_scripts"]
    assert len(scripts) == 1
    assert scripts[0]["matches"] == [
        "http://127.0.0.1:5000/live/practice",
        "http://127.0.0.1:5000/live/practice/submit",
    ]
    assert not any("*" in match for match in scripts[0]["matches"])
    assert scripts[0]["js"] == ["content/practice_page.js"]
    assert not scripts[0].get("all_frames", False)


def test_manifest_has_no_remote_code_or_extra_surfaces() -> None:
    manifest = _manifest()
    for key in (
        "externally_connectable",
        "web_accessible_resources",
        "content_security_policy",
        "update_url",
        "key",
        "oauth2",
        "commands",
        "devtools_page",
        "chrome_url_overrides",
    ):
        assert key not in manifest, key
    text = json.dumps(manifest)
    assert "unsafe-eval" not in text
    assert "http://127.0.0.1" in text


def test_manifest_references_exist_and_use_ghost_icons_only() -> None:
    manifest = _manifest()
    refs = list(manifest["icons"].values()) + list(manifest["action"]["default_icon"].values())
    refs += [manifest["background"]["service_worker"], manifest["action"]["default_popup"]]
    refs += [manifest["options_ui"]["page"]]
    for ref in refs:
        assert (EXT / ref).is_file(), ref
    for ref in manifest["icons"].values():
        assert ref.startswith("icons/icon-") and ref.endswith(".png")
