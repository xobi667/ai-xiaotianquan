"""Free public search endpoints and domain-scoped index fallbacks (Python 3.10+)."""
from __future__ import annotations

import json
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

USER_AGENT = "find-projects/1.0 (public project discovery)"
DOMAINS = {
    "github": "github.com", "gitlab": "gitlab.com", "gitee": "gitee.com",
    "codeberg": "codeberg.org", "x": "x.com", "zhihu": "zhihu.com", "reddit": "reddit.com",
    "v2ex": "v2ex.com", "hackernews": "news.ycombinator.com", "bilibili": "bilibili.com",
    "xiaohongshu": "xiaohongshu.com", "douyin": "douyin.com", "kuaishou": "kuaishou.com",
    "juejin": "juejin.cn", "linuxdo": "linux.do",
    "youtube": "youtube.com", "skills": "skills.sh", "npm": "npmjs.com",
    "pypi": "pypi.org", "mcp": "registry.modelcontextprotocol.io",
}
FORGES = {"github", "gitlab", "gitee", "codeberg"}
CATALOGS = {"skills", "npm", "pypi", "mcp"}
TRACKING = {"fbclid", "gclid", "ref_src", "ref_url", "spm",
            "xsec_token", "share_token", "token", "sign", "_signature", "mstoken", "access_token"}


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def request(url, params=None, *, payload=None, accept="application/json", timeout=12):
    if params:
        url += "?" + urlencode(params)
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if body is not None:
        headers["Content-Type"] = "application/json"
    with urlopen(Request(url, data=body, headers=headers), timeout=timeout) as response:
        data = response.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            raise ValueError("response exceeded 8 MiB")
        return data


def get_json(url, params=None, **kwargs):
    return json.loads(request(url, params, **kwargs))


def failure(exc):
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout"
    if isinstance(exc, URLError):
        return str(exc.reason)[:170]
    return str(exc)[:170]


def canonical(url):
    if not isinstance(url, str):
        return ""
    try:
        p = urlsplit(url.strip())
        if p.scheme not in {"http", "https"} or not p.hostname or p.username or p.password:
            return ""
        host = p.hostname.lower().removeprefix("www.")
        port = p.port
    except ValueError:
        return ""
    if host in {"twitter.com", "mobile.twitter.com"}:
        host = "x.com"
    path = p.path.rstrip("/")
    if host == "github.com" and re.fullmatch(r"/[^/]+/[^/]+", path):
        path = path.removesuffix(".git").lower()
    if port and port not in {80, 443}:
        host += f":{port}"
    params = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
              if not k.lower().startswith("utm_") and k.lower() not in TRACKING]
    return urlunsplit(("https", host, path, urlencode(sorted(params)), ""))


def item(title, url, kind, **fields):
    return {"title": title or url, "url": url, "kind": kind,
            **{key: value for key, value in fields.items() if value is not None and value != ""}}


def github(query, limit):
    data = get_json("https://api.github.com/search/repositories",
                    {"q": query, "per_page": limit})
    return [item(r["full_name"], r["html_url"], "project", summary=r["description"],
                 stars=r["stargazers_count"], updated=r["pushed_at"],
                 license=(r.get("license") or {}).get("spdx_id")) for r in data["items"]]


def gitlab(query, limit):
    data = get_json("https://gitlab.com/api/v4/projects",
                    {"search": query, "simple": "true", "per_page": limit})
    return [item(r["path_with_namespace"], r["web_url"], "project", summary=r.get("description"),
                 stars=r.get("star_count"), updated=r.get("last_activity_at")) for r in data]


def gitee(query, limit):
    data = get_json("https://gitee.com/api/v5/search/repositories", {"q": query, "per_page": limit})
    return [item(r["full_name"], r["html_url"], "project", summary=r.get("description"),
                 stars=r.get("stargazers_count"), updated=r.get("pushed_at")) for r in data]


def codeberg(query, limit):
    data = get_json("https://codeberg.org/api/v1/repos/search", {"q": query, "limit": limit})
    return [item(r["full_name"], r["html_url"], "project", summary=r.get("description"),
                 stars=r.get("stars_count"), updated=r.get("updated_at")) for r in data["data"]]


def hackernews(query, limit):
    data = get_json("https://hn.algolia.com/api/v1/search",
                    {"tags": "story", "query": query, "hitsPerPage": limit})
    return [item(r["title"], "https://news.ycombinator.com/item?id=" + r["objectID"], "post",
                 linked_url=r.get("url"), votes=r.get("points"), comments=r.get("num_comments"),
                 published=r.get("created_at")) for r in data["hits"]]


def reddit(query, limit):
    data = get_json("https://www.reddit.com/search.json", {"q": query, "limit": limit, "raw_json": 1})
    items = [r["data"] for r in data["data"]["children"]]
    return [item(r["title"], "https://www.reddit.com" + r["permalink"], "post",
                 votes=r.get("score"), comments=r.get("num_comments"),
                 linked_url=r.get("url_overridden_by_dest")) for r in items]


def skills(query, limit):
    data = get_json("https://skills.sh/api/search", {"q": query, "limit": limit})
    return [item(r.get("name"), "https://skills.sh/" + r["id"], "skill",
                 repository="https://github.com/" + r["source"], installs=r.get("installs"))
            for r in data["skills"] if r.get("id") and r.get("source")]


def npm(query, limit):
    data = get_json("https://registry.npmjs.org/-/v1/search", {"text": query, "size": limit})
    rows = []
    for entry in data["objects"]:
        r = entry["package"]
        rows.append(item(r["name"], r["links"]["npm"], "package", summary=r.get("description"),
                         repository=r["links"].get("repository"), version=r.get("version"),
                         ecosystem="npm", package=r["name"], updated=r.get("date")))
    return rows


def mcp(query, limit):
    data = get_json("https://registry.modelcontextprotocol.io/v0.1/servers",
                    {"search": query, "limit": limit})
    rows = []
    for entry in data["servers"]:
        r = entry["server"]
        repo = (r.get("repository") or {}).get("url")
        url = repo or r.get("websiteUrl")
        if url:
            rows.append(item(r.get("title") or r["name"], url, "mcp", summary=r.get("description"),
                             repository=repo, version=r.get("version")))
    return rows


NATIVE = {"github": github, "gitlab": gitlab, "gitee": gitee, "codeberg": codeberg,
          "hackernews": hackernews, "reddit": reddit, "skills": skills, "npm": npm, "mcp": mcp}


def public_index(platform, query, limit):
    domain = DOMAINS[platform]
    xml = request("https://www.bing.com/search", {"q": f"site:{domain} {query}", "format": "rss"},
                  accept="application/rss+xml, application/xml, text/xml", timeout=9)
    try:
        channel = ElementTree.fromstring(xml).find("channel")
    except ElementTree.ParseError as exc:
        raise ValueError("index did not return readable RSS") from exc
    if channel is None:
        raise ValueError("index did not return an RSS channel")
    rows = []
    for node in channel.findall("item"):
        url = canonical(node.findtext("link"))
        host = urlsplit(url).hostname or ""
        if host != domain and not host.endswith("." + domain):
            continue
        # An indexed page can be a profile, directory, article, issue or project.
        # Keep it as a lead until someone opens the original.
        snippet = re.sub("<[^>]+>", " ", unescape(node.findtext("description") or ""))
        rows.append(item(node.findtext("title"), url, "lead", summary=" ".join(snippet.split())))
    return rows[:limit]


def scan_platform(platform, queries, limit):
    found, coverage = [], []
    native_block = ""
    def attempt(query, route):
        nonlocal native_block
        entry = {"platform": platform, "query": query, "route": route, "checked_at": now()}
        try:
            rows = (public_index(platform, query, limit) if route == "public_index"
                    else NATIVE[platform](query, limit))
            entry.update(status="found" if rows else "no_match", count=len(rows))
            found.extend((r, platform, route, query) for r in rows)
        except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError) as exc:
            entry.update(status="unavailable", count=0, reason=failure(exc))
            if route != "public_index" and isinstance(exc, HTTPError) and exc.code in {401, 403, 429}:
                native_block = entry["reason"]
        coverage.append(entry)
        return entry

    niche_queries = []
    for query in queries:
        if platform in NATIVE and not native_block:
            native = attempt(query, "native")
            if platform == "github" and native["status"] != "unavailable" and "stars:" not in query.lower():
                niche_queries.append(query + " stars:<100")
            if native["count"]:
                continue
        attempt(query, "public_index")
    for query in niche_queries:
        if native_block:
            break
        attempt(query, "native_low_stars")
    return found, coverage


def merge_rows(records):
    merged = {}
    for row, platform, route, query in records:
        url = canonical(row.get("url"))
        if not url:
            continue
        current = merged.setdefault(url, {"url": url, "origins": []})
        prefer = current.get("kind") == "lead" and row.get("kind") != "lead"
        for key, value in row.items():
            if key not in {"url", "origins"} and (key not in current or prefer):
                current[key] = value
        origin = {"platform": platform, "route": route, "query": query}
        if origin not in current["origins"]:
            current["origins"].append(origin)
    return list(merged.values())


def gather(queries, platforms, limit):
    with ThreadPoolExecutor(max_workers=min(10, len(platforms))) as pool:
        results = list(pool.map(lambda p: scan_platform(p, queries, limit), platforms))
    records = [r for rows, _ in results for r in rows]
    return records, [c for _, coverage in results for c in coverage]
