#!/usr/bin/env python3
"""One entry point for discovery, optional tools, provenance checks and reviewed results."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import quote

from advisories import audit
from creators import SOCIAL, collect, import_export
from engines import REGISTRY, SEARCH_TOOLS, TOOLS, doctor, run_engine, setup
from reporting import report
from sources import DOMAINS, canonical, failure, gather, get_json, merge_rows, now, request


def write_result(value, output):
    content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if not output:
        sys.stdout.write(content)
        return
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(content)
        except BaseException:
            tmp.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    print(str(path.resolve()), file=sys.stderr)


def choose(csv, allowed):
    values = list(dict.fromkeys(x.strip() for x in csv.split(",") if x.strip()))
    unknown = set(values) - set(allowed)
    if unknown or not values:
        raise ValueError(f"expected names from {', '.join(allowed)}; got {csv}")
    return values


def search(args):
    if not 1 <= args.limit <= 50:
        raise ValueError("--limit must be between 1 and 50 per platform and query")
    queries = list(dict.fromkeys(q.strip() for q in (args.query or [args.topic]) if q.strip()))
    if not queries or not args.topic.strip():
        raise ValueError("topic and search queries cannot be blank")
    platforms = list(DOMAINS)
    if args.platforms:
        platforms = choose(args.platforms, DOMAINS)
    elif args.kind == "post":
        platforms = [p for p in platforms if p not in {"npm", "pypi", "skills", "mcp"}]
    elif args.kind == "skill":
        platforms = ["skills", "github", *[p for p in platforms if p not in {"skills", "github", "pypi", "npm"}]]
    health = doctor()
    if args.engines == "auto":
        extra = [n for n in SEARCH_TOOLS if health[n]["status"] == "entry_found"] if not args.platforms else []
    else:
        extra = [] if args.engines == "none" else choose(args.engines, SEARCH_TOOLS)
    # Each engine gets the best matching language, while native/index routes try every query.
    def engine_query(name):
        if name == "last30days-cn":
            return next((q for q in queries if re.search(r"[\u3400-\u9fff]", q)), queries[0])
        return next((q for q in queries if q.isascii()), queries[0])
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(run_engine, n, engine_query(n), args.limit) for n in extra]
        records, coverage = gather(queries, platforms, args.limit)
        for job in jobs:
            additional, attempts = job.result()
            records.extend(additional)
            coverage.extend(attempts)
    leads = merge_rows(records)
    return {"topic": args.topic, "kind": args.kind, "checked_at": now(), "queries": queries,
            "lead_count": len(leads), "per_query_limit": args.limit, "coverage": coverage,
            "leads": leads, "optional_tools": {n: h["status"] for n, h in health.items() if n in TOOLS}}


def skill_link(repo, name, ref):
    repo = repo.removeprefix("https://github.com/").strip("/").removesuffix(".git")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not re.fullmatch(r"[\w.-]+", name):
        raise ValueError("supply a GitHub owner/repo and a Skill name")
    base = f"https://api.github.com/repos/{repo}"
    ref = ref or get_json(base)["default_branch"]
    tree = get_json(base + "/git/trees/" + quote(ref, safe=""), {"recursive": 1})
    sha = tree["sha"]
    paths = [entry["path"] for entry in tree["tree"] if entry.get("type") == "blob"
             and entry["path"].split("/")[-1] == "SKILL.md"]
    paths.sort(key=lambda p: (p.split("/")[-2:-1] != [name], p != "SKILL.md", len(p)))
    problems = []
    for path in paths[:25]:
        tail = f"{sha}/{quote(path, safe='/')}"
        try:
            text = request(f"https://raw.githubusercontent.com/{repo}/{tail}", accept="text/plain").decode("utf-8-sig")
        except (OSError, UnicodeError) as exc:
            problems.append(failure(exc))
            continue
        front = re.match(r"^---\r?\n(.*?)\r?\n---(?:\s|$)", text, re.S)
        if front and re.search(r"^name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$", front[1], re.M):
            return {"status": "verified", "name": name, "repository": repo, "commit": sha,
                    "skill_url": f"https://github.com/{repo}/blob/{tail}"}
    return {"status": "not_verified", "paths_checked": min(25, len(paths)), "tree_truncated": tree["truncated"],
            "remaining_paths": max(0, len(paths) - 25), "errors": problems}


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    s = sub.add_parser("search", help="search free public sources; results are discovery leads")
    s.add_argument("topic")
    s.add_argument("--query", action="append", help="search phrase; repeat for Chinese and English")
    s.add_argument("--kind", choices=["project", "skill", "post"], default="project")
    s.add_argument("--platforms", help="comma-separated platform names; see doctor")
    s.add_argument("--engines", default="auto", help="auto, none, or comma-separated optional tools")
    s.add_argument("--limit", type=int, default=12, help="per-source, per-query page size (default 12)")
    sub.add_parser("doctor", help="show available entries and prerequisites without changing settings")
    s = sub.add_parser("setup", help="prepare one pinned optional tool in the user cache")
    s.add_argument("tool", choices=TOOLS)
    s = sub.add_parser("skill-link", help="verify the exact SKILL.md at a repository revision")
    s.add_argument("repo")
    s.add_argument("name")
    s.add_argument("--ref")
    s = sub.add_parser("audit", help="query package@version and/or commit against public advisories")
    for field in ["package", "ecosystem", "version", "commit"]:
        s.add_argument("--" + field)
    s = sub.add_parser("creators", help="find works by keyword and trace links shared by creators")
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--platforms", default=",".join(SOCIAL))
    s.add_argument("--url", action="append", default=[], help="open a specific public work; repeatable")
    s.add_argument("--limit", type=int, default=2, help="number of search cards to open per platform and route")
    s.add_argument("--no-browser", action="store_true", help="use public HTTP search and metadata only")
    s.add_argument("--cdp", help="existing authorized browser, e.g. http://127.0.0.1:9222")
    s.add_argument("--captions", type=Path, help="SRT/VTT associated with one --url")
    s = sub.add_parser("import-posts", help="trace existing MediaCrawler JSON/JSONL exports")
    s.add_argument("--platform", choices=SOCIAL, required=True)
    s.add_argument("--works", type=Path, nargs="+", required=True)
    s.add_argument("--comments", type=Path, nargs="+", default=[])
    s = sub.add_parser("report", help="turn verified evidence into a ranked Markdown report")
    s.add_argument("review", type=Path)
    s.add_argument("--search-results", type=Path, help="include the original CLI coverage ledger")
    s.add_argument("--creator-results", type=Path, action="append", default=[],
                   help="include works and their source trails from creators/import-posts")
    for parser in sub.choices.values():
        parser.add_argument("-o", "--output", help="write UTF-8 to this file instead of stdout")
    return p


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args()
    if args.action == "search":
        value = search(args)
    elif args.action == "doctor":
        value = {"python": sys.version.split()[0], "platforms": list(DOMAINS), "upstreams": doctor()}
    elif args.action == "setup":
        value = setup(args.tool)
    elif args.action == "audit":
        value = audit(args.ecosystem, args.package, args.version, args.commit)
    elif args.action == "skill-link":
        value = skill_link(args.repo, args.name, args.ref)
    elif args.action == "creators":
        value = collect(args.query, choose(args.platforms, SOCIAL), args.url, args.limit,
                        not args.no_browser, args.cdp, args.captions)
    elif args.action == "import-posts":
        value = {"checked_at": now(), "works": import_export(args.platform, args.works, args.comments),
                 "coverage": [{"platform": args.platform, "route": "existing_export", "status": "read"}]}
    else:
        data = json.loads(args.review.read_text(encoding="utf-8-sig"))
        if args.search_results:
            raw = json.loads(args.search_results.read_text(encoding="utf-8-sig"))
            if raw["topic"] != data["topic"]:
                raise ValueError("review topic differs from search results")
            data["coverage"] = raw["coverage"] + data.get("coverage", [])
            data.setdefault("checked_at", raw["checked_at"])
        for path in args.creator_results:
            batch = json.loads(path.read_text(encoding="utf-8-sig"))
            data.setdefault("creator_works", []).extend(batch["works"])
            if batch.get("checked_at"):
                data.setdefault("checked_at", batch["checked_at"])
            data.setdefault("coverage", []).extend(batch.get("coverage", []))
            for w in batch["works"]:
                data["coverage"].extend({"platform": w["platform"], "route": "work/" + c["section"],
                                         "status": c["status"], "reason": c.get("reason", "")} for c in w["coverage"])
        value = report(data)
    write_result(value, args.output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit("find-projects: " + str(error))
