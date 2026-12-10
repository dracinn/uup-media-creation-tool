"""uupdump.net API client.

The JSON API (api.uupdump.net) lists builds/languages/editions and resolves single-edition file
sets. Multi-edition sets (e.g. core;professional) are only served by the website's aria2 script
endpoint, which is also what uupdump's own download scripts use, so downloads go through that.
"""

import json
import re
import time
import urllib.parse
import urllib.request

from .util import WinIsoError, log

API = "https://api.uupdump.net"
SITE = "https://uupdump.net"
UA = "winiso/0.1 (+macOS UUP ISO builder)"


def _get(url, *, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8")
        except Exception as e:  # network hiccups, 5xx from cloudflare
            last = e
            time.sleep(2 * (attempt + 1))
    raise WinIsoError(f"request failed: {url}: {last}")


def _api(endpoint, **params):
    url = f"{API}/{endpoint}?{urllib.parse.urlencode(params, safe=';')}"
    data = json.loads(_get(url))
    resp = data.get("response", {})
    if "error" in resp:
        raise WinIsoError(f"uupdump {endpoint}: {resp['error']}")
    return resp


def list_builds(search="", arch=None):
    resp = _api("listid.php", search=search, sortByDate=1)
    builds = resp.get("builds", [])
    if isinstance(builds, dict):
        builds = list(builds.values())
    if arch:
        builds = [b for b in builds if b["arch"] == arch]
    return builds


def find_build(build=None, arch="amd64", title_match="Windows 11, version"):
    """Newest feature-update listing (not 'Preview Update'/.NET) for a build number or search term."""
    candidates = list_builds(search=build or "Windows 11", arch=arch)
    for b in candidates:
        if title_match and not b["title"].startswith(title_match):
            continue
        if build and "." in build and b["build"] != build:
            continue
        if build and "." not in build and b["build"].split(".")[0] != build:
            continue
        return b
    raise WinIsoError(f"no uupdump listing found for build={build!r} arch={arch}")


def list_langs(build_id):
    return _api("listlangs.php", id=build_id)["langList"]


def list_editions(build_id, lang):
    resp = _api("listeditions.php", id=build_id, lang=lang)
    return resp["editionList"], resp.get("editionFancyNames", {})


def get_files(build_id, lang, edition):
    """Single-edition file map {name: {url, sha1, size}} from the JSON API."""
    return _api("get.php", id=build_id, lang=lang, edition=edition)


def aria2_script(build_id, lang, editions):
    """aria2c input file for the whole set (same endpoint uupdump's download scripts use)."""
    query = urllib.parse.urlencode(
        {"id": build_id, "pack": lang, "edition": ";".join(editions), "aria2": 2}
    )
    text = _get(f"{SITE}/get.php?{query}")
    m = re.search(r"#UUPDUMP_ERROR:(.*)", text)
    if m:
        raise WinIsoError(
            f"uupdump could not fetch the file set from Windows Update: {m.group(1).strip()}"
        )
    names = re.findall(r"^\s+out=(.+)$", text, re.M)
    if not names:
        raise WinIsoError("uupdump returned an empty aria2 script")
    log(f"uupdump: {len(names)} files in set")
    return text
