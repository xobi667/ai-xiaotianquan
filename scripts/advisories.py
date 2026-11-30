"""Version-specific, read-only checks against public advisory databases."""
from __future__ import annotations

import re
from urllib.parse import quote, urlencode

from sources import failure, get_json, now

GH_ECOSYSTEMS = {"npm": "npm", "PyPI": "pip", "crates.io": "rust", "Go": "go",
                 "Maven": "maven", "NuGet": "nuget", "Packagist": "composer",
                 "RubyGems": "rubygems", "Hex": "erlang", "SwiftURL": "swift"}


def audit(ecosystem=None, package=None, version=None, commit=None):
    if any([ecosystem, package, version]) and not all([ecosystem, package, version]):
        raise ValueError("use --ecosystem, --package and --version together")
    if commit and not re.fullmatch(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?", commit):
        raise ValueError("--commit must be a full hexadecimal Git commit ID")
    if not package and not commit:
        raise ValueError("supply an exact package version or a Git commit")
    queries = []
    if package:
        queries.append(("OSV package", {"package": {"ecosystem": ecosystem, "name": package}, "version": version}))
    if commit:
        queries.append(("OSV commit", {"commit": commit}))
    findings, checks = {}, []
    for label, payload in queries:
        try:
            data = get_json("https://api.osv.dev/v1/query", payload=payload)
            for vuln in data.get("vulns", []):
                if vuln.get("withdrawn"):
                    continue
                code = vuln["id"]
                malicious = any(v.startswith("MAL-") for v in [code, *vuln.get("aliases", [])])
                findings[code] = {"id": code, "kind": "malware" if malicious else "vulnerability",
                                  "url": "https://osv.dev/vulnerability/" + quote(code, safe="")}
            checks.append({"source": label, "status": "checked"})
        except (OSError, ValueError, TypeError, KeyError) as exc:
            checks.append({"source": label, "status": "unavailable", "reason": failure(exc)})
    if package and ecosystem in GH_ECOSYSTEMS:
        for category in ("malware", "reviewed"):
            params = {"ecosystem": GH_ECOSYSTEMS[ecosystem], "affects": f"{package}@{version}",
                      "type": category, "per_page": 100}
            base = "https://api.github.com/advisories"
            check = {"source": "GitHub " + category, "url": base + "?" + urlencode(params)}
            try:
                data = get_json(base, params)
                if not isinstance(data, list):
                    raise ValueError("unexpected advisory response")
                for advisory in data:
                    if not advisory.get("withdrawn_at"):
                        code = advisory["ghsa_id"]
                        findings[code] = {"id": code, "kind": "malware" if category == "malware" else "vulnerability",
                                          "url": advisory["html_url"]}
                check["status"] = "checked"
            except (OSError, ValueError, TypeError, KeyError) as exc:
                check.update(status="unavailable", reason=failure(exc))
            checks.append(check)
    if any(f["kind"] == "malware" for f in findings.values()):
        status = "malicious"
    elif findings:
        status = "known_vulnerability"
    elif all(c["status"] == "checked" for c in checks):
        status = "no_listed_record"
    else:
        status = "incomplete"
    return {"status": status, "package": package, "ecosystem": ecosystem, "version": version, "commit": commit,
            "checked_at": now(), "checks": checks, "findings": list(findings.values())}
