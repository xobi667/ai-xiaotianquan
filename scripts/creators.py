"""Trace public works back to repositories. MediaCrawler export support is data-only."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import quote, urlsplit

from sources import canonical, failure, get_json, now, public_index

SOCIAL = ["douyin", "kuaishou", "xiaohongshu", "bilibili"]
SEARCH_PAGES = {"douyin": "https://www.douyin.com/search/{}?type=video",
                "kuaishou": "https://www.kuaishou.com/search/video?searchKey={}",
                "xiaohongshu": "https://www.xiaohongshu.com/search_result?keyword={}",
                "bilibili": "https://search.bilibili.com/all?keyword={}"}
WORK_PATHS = {"douyin": r"^/(?:video|note)/(\d+)", "kuaishou": r"^/short-video/([\w-]+)",
              "xiaohongshu": r"^/(?:explore|discovery/item|search_result)/([a-fA-F0-9]{16,})",
              "bilibili": r"^/video/(BV[a-zA-Z0-9]+|av\d+)"}
HOSTS = {"douyin": "douyin.com", "kuaishou": "kuaishou.com",
         "xiaohongshu": "xiaohongshu.com", "bilibili": "bilibili.com"}
REPOS = re.compile(r"(?i)(?<![a-z0-9_./-])(?:https?://)?(?:www\.)?(github\.com|gitee\.com|codeberg\.org|gitlab\.com|gitcode\.com)/([a-z0-9_.-]+(?:/[a-z0-9_.-]+)+)")
RESERVED = {"topics", "search", "explore", "orgs", "users", "settings", "features", "marketplace",
            "collections", "about", "sponsors", "notifications", "site", "login", "help", "api", "groups"}


def share_url(url):
    public = canonical(url)
    if not public:
        return ""
    p = urlsplit(public)
    if p.netloc in HOSTS.values():
        return p._replace(netloc="www." + p.netloc).geturl()
    return public


def identify(url):
    p = urlsplit(share_url(url))
    for platform, host in HOSTS.items():
        if p.hostname == host or (p.hostname or "").endswith("." + host):
            match = re.match(WORK_PATHS[platform], p.path, re.I)
            if match:
                return platform, match[1]
    return None, None


def post(platform, url, work_id, title=""):
    return {"platform": platform, "url": share_url(url), "work_id": str(work_id), "title": title,
            "author": None, "author_id": None, "profile_url": None, "followers": None,
            "likes": None, "comments": None, "date": None, "checked_at": now(),
            "repo_mentions": [], "name_leads": [], "link_leads": [], "locator_hints": [], "coverage": []}


def mark(work, section, state, reason=None):
    row = {"section": section, "status": state}
    if reason:
        row["reason"] = reason
    work["coverage"].append(row)


def observe(work, section, text, source_url=None, *, at=None, comment_id=None):
    text = unescape(str(text or "")).replace("／", "/").replace("．", ".")
    evidence = share_url(source_url or work["url"])
    # The fragment identifies a public comment. Keep it in the evidence permalink.
    if source_url and re.fullmatch(r"reply\d+", urlsplit(source_url).fragment):
        evidence += "#" + urlsplit(source_url).fragment
    if section in {"title", "description", "subtitle", "author_comment", "pinned_author_comment", "provided_subtitle"}:
        for place in ["置顶评论", "评论区", "个人主页", "主页简介"]:
            if re.search(r"(?:仓库|源码|项目名|地址|链接).{0,20}" + place + "|" + place + r".{0,20}(?:仓库|源码|项目名|地址|链接)", text):
                hint = {"location": place, "source": evidence, "section": section}
                if hint not in work["locator_hints"]:
                    work["locator_hints"].append(hint)
    for match in REPOS.finditer(text):
        host, path = match.groups()
        parts = path.rstrip(".").split("/")
        if parts[0].lower() in RESERVED or len(parts) < 2:
            continue
        if host.lower() == "gitlab.com":
            parts = parts[:parts.index("-")] if "-" in parts else parts
        else:
            parts = parts[:2]
        url = canonical("https://" + host + "/" + "/".join(parts).removesuffix(".git"))
        record = {"repository": url, "section": section, "source": evidence,
                  "excerpt": " ".join(text[max(0, match.start()-22):match.end()+22].split())}
        if at is not None:
            record["timestamp_s"] = at
        if comment_id:
            record["comment_id"] = str(comment_id)
        if record not in work["repo_mentions"]:
            work["repo_mentions"].append(record)
    words = r"(?:开源(?:项目|工具|软件|剪辑器)?|项目名(?:叫|为)?|仓库名(?:叫|为)?|工具叫)\s*[「“《:：]?\s*([A-Za-z][A-Za-z0-9_.-]{2,}(?:/[A-Za-z0-9_.-]+)?)"
    shorthand = r"(?<![A-Za-z0-9_./-])([A-Za-z0-9][A-Za-z0-9_-]{1,38}/[A-Za-z0-9][A-Za-z0-9_.-]{1,80})(?![A-Za-z0-9_/.-])"
    for match in [*re.finditer(words, text), *re.finditer(shorthand, text)]:
        name = match[1].rstrip(".")
        if name.casefold() in {"https", "http", "github", "github.com", "gitee.com", "www"}:
            continue
        hint = {"name": name, "section": section, "source": evidence}
        if at is not None:
            hint["timestamp_s"] = at
        if hint not in work["name_leads"]:
            work["name_leads"].append(hint)
    for match in re.finditer(r"https?://[a-zA-Z0-9./_?%#&=+~:@-]+", text):
        target = share_url(match[0].rstrip("."))
        if not target or REPOS.match(target) or target == share_url(work["url"]):
            continue
        host = urlsplit(target).hostname or ""
        if any(host == d or host.endswith("." + d) for d in HOSTS.values()):
            continue
        lead = {"url": target, "section": section, "source": evidence}
        if lead not in work["link_leads"]:
            work["link_leads"].append(lead)


def utc_date(value):
    if isinstance(value, (int, float)) or str(value or "").isdigit():
        n = float(value)
        if n > 10**11:
            n /= 1000
        try:
            return datetime.fromtimestamp(n, timezone.utc).date().isoformat() if n > 0 else None
        except (OverflowError, OSError, ValueError):
            return None
    return str(value)[:10] if value else None


def bili_api(path, params):
    data = get_json("https://api.bilibili.com/" + path, params)
    if data.get("code") != 0:
        raise ValueError(f"Bilibili code {data.get('code')}: {data.get('message', '')[:90]}")
    return data["data"]


def bili_work(url, work_id):
    work = post("bilibili", url, work_id)
    key = {"bvid": work_id} if work_id.startswith("BV") else {"aid": work_id[2:]}
    try:
        v = bili_api("x/web-interface/view", key)
        owner, stat = v["owner"], v["stat"]
        work.update(title=v["title"], author=owner["name"], author_id=str(owner["mid"]),
                    profile_url="https://space.bilibili.com/" + str(owner["mid"]), likes=stat.get("like"),
                    comments=stat.get("reply"), date=utc_date(v.get("pubdate")))
        observe(work, "title", v["title"])
        observe(work, "description", v.get("desc"))
        mark(work, "description", "read")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        mark(work, "description", "unavailable", failure(exc))
        return work
    try:
        profile = bili_api("x/web-interface/card", {"mid": owner["mid"]})
        work["followers"] = profile.get("follower")
        observe(work, "profile", profile["card"].get("sign"), work["profile_url"])
        mark(work, "profile", "read")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        mark(work, "profile", "unavailable", failure(exc))
    try:
        body = bili_api("x/v2/reply", {"oid": v["aid"], "type": 1, "pn": 1, "ps": 20, "sort": 2})
        pinned = (body.get("upper") or {}).get("top") or (body.get("top") or {}).get("upper")
        seen = set()
        visible = ([pinned] if isinstance(pinned, dict) else []) + (body.get("replies") or [])
        for thread in list(visible):
            visible.extend(thread.get("replies") or [])
        for r in visible:
            if r.get("rpid") in seen:
                continue
            seen.add(r.get("rpid"))
            owner_comment = str(r.get("mid")) == work["author_id"]
            section = "pinned_author_comment" if r is pinned and owner_comment else (
                "pinned_comment" if r is pinned else "author_comment" if owner_comment else "comment")
            observe(work, section, (r.get("content") or {}).get("message"), url + "#reply" + str(r.get("rpid")),
                    comment_id=r.get("rpid"))
        mark(work, "comments", "read_sample", f"{len(seen)} visible comments and replies")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        mark(work, "comments", "unavailable", failure(exc))
    try:
        player = bili_api("x/player/v2", {"aid": v["aid"], "cid": v["cid"]})
        tracks = (player.get("subtitle") or {}).get("subtitles") or []
        if tracks:
            track = next((t for t in tracks if str(t.get("lan", "")).startswith("zh")), tracks[0])
            track_url = str(track.get("subtitle_url", ""))
            track_url = "https:" + track_url if track_url.startswith("//") else track_url
            host = urlsplit(track_url).hostname or ""
            if urlsplit(track_url).scheme != "https" or not any(host == d or host.endswith("." + d) for d in ["hdslb.com", "bilibili.com", "bilivideo.com"]):
                raise ValueError("subtitle URL not on a public Bilibili media host")
            for line in get_json(track_url).get("body", []):
                observe(work, "subtitle", line.get("content"), at=line.get("from"))
            mark(work, "subtitle", "read")
        else:
            mark(work, "subtitle", "no_public_track")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        mark(work, "subtitle", "unavailable", failure(exc))
    return work


def keyword_search(platform, query, limit):
    native_error = ""
    if platform == "bilibili":
        try:
            data = bili_api("x/web-interface/search/type", {"search_type": "video", "keyword": query, "page": 1})
            rows = [{"url": "https://www.bilibili.com/video/" + r["bvid"],
                     "title": unescape(re.sub(r"<[^>]+>", "", r["title"]))} for r in data.get("result", [])[:limit]]
            if rows:
                return rows, "native", ""
            native_error = "no_match"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            native_error = failure(exc)
    try:
        results = public_index(platform, query, limit)
        return [r for r in results if identify(r["url"])[0] == platform], "public_index", native_error
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [], "unavailable", "; ".join(filter(None, [native_error, failure(exc)]))


def read_rows(path):
    content = Path(path).read_text(encoding="utf-8-sig").strip()
    if not content:
        return []
    try:
        data = json.loads(content)
        rows = data if isinstance(data, list) else [data]
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in content.splitlines() if line.strip()]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("expected JSON records or JSONL objects")
    return rows


def import_export(platform, work_files, comment_files):
    works = {}
    keys = {"douyin": "aweme_id", "kuaishou": "video_id", "xiaohongshu": "note_id", "bilibili": "video_id"}
    key = keys[platform]
    for path in work_files:
        for row in read_rows(path):
            ident = str(row.get(key) or "")
            if not ident or row.get("comment_id"):
                continue
            url = row.get({"douyin": "aweme_url", "xiaohongshu": "note_url"}.get(platform, "video_url"))
            if identify(url)[0] != platform:
                if platform == "bilibili" and ident.isdigit():
                    token = "av" + ident
                else:
                    token = ident
                template = {"douyin": "https://www.douyin.com/video/{}", "kuaishou": "https://www.kuaishou.com/short-video/{}",
                            "xiaohongshu": "https://www.xiaohongshu.com/explore/{}", "bilibili": "https://www.bilibili.com/video/{}"}
                url = template[platform].format(quote(token, safe=""))
            if identify(url)[0] != platform:
                continue
            work = post(platform, url, ident, row.get("title") or "")
            # creator_hash in newer exports is a pseudonym. Never label it a public user ID.
            work.update(author=row.get("nickname"), author_id=row.get("user_id") or row.get("public_author_id"),
                        likes=row.get("liked_count"), comments=row.get("comment_count", row.get("video_comment")),
                        date=utc_date(row.get("create_time") or row.get("time")),
                        observed_at=utc_date(row.get("last_modify_ts") or row.get("add_ts")))
            observe(work, "title", work["title"])
            observe(work, "description", row.get("desc"))
            mark(work, "description", "imported_export")
            works[ident] = work
    for path in comment_files:
        for row in read_rows(path):
            work = works.get(str(row.get(key)))
            if not work or not row.get("comment_id"):
                continue
            author_id = work["author_id"]
            by_author = author_id and str(row.get("user_id")) == str(author_id)
            section = "author_comment" if by_author else "comment"
            evidence = work["url"]
            if platform == "bilibili" and str(row["comment_id"]).isdigit():
                evidence += "#reply" + str(row["comment_id"])
            observe(work, section, row.get("content"), evidence, comment_id=row["comment_id"])
            if not any(c["section"] == "comments" for c in work["coverage"]):
                mark(work, "comments", "imported_export")
    return list(works.values())


def add_captions(work, path):
    content = Path(path).read_text("utf-8-sig")
    stamp = None
    for block in re.split(r"\r?\n\s*\r?\n", content):
        text = []
        for line in block.splitlines():
            if "-->" in line:
                nums = line.split("-->", 1)[0].strip().replace(",", ".").split(":")
                try:
                    stamp = sum(float(n) * 60**i for i, n in enumerate(reversed(nums)))
                except ValueError:
                    stamp = None
            elif line and not line.isdigit() and line != "WEBVTT":
                text.append(re.sub(r"<[^>]+>", "", line))
        normalized = " ".join(text)
        normalized = re.sub(r"(?i)github\s*(?:点|dot)\s*com\s*(?:斜杠|slash)\s*", "github.com/", normalized)
        normalized = re.sub(r"\s*(?:斜杠| slash )\s*", "/", normalized)
        observe(work, "provided_subtitle", normalized, at=stamp)
    mark(work, "provided_subtitle", "read")


def combine(works):
    merged = {}
    for work in works:
        key = work["platform"], work["work_id"]
        if key not in merged:
            merged[key] = work
            continue
        existing = merged[key]
        for field, value in work.items():
            if field in {"coverage", "repo_mentions", "name_leads", "link_leads", "locator_hints"}:
                collected = existing.setdefault(field, [])
                collected.extend(item for item in value if item not in collected)
            elif not existing.get(field) and existing.get(field) != 0 and value is not None:
                existing[field] = value
    for work in merged.values():
        if any(r["status"] in {"read", "read_sample"} for r in work["coverage"]):
            work["coverage"] = [r for r in work["coverage"] if r["status"] != "awaiting_original"]
    return list(merged.values())


def collect(query, platforms, urls, limit, use_browser, cdp, captions=None):
    from concurrent.futures import ThreadPoolExecutor
    import subprocess
    import creator_opencli
    from engines import command

    if not 1 <= limit <= 20 or not (query or urls):
        raise ValueError("provide a keyword or public work URL, and a limit between 1 and 20")
    if captions and len(urls) != 1:
        raise ValueError("--captions needs exactly one --url to attribute the transcript")
    if any(identify(u)[0] is None for u in urls):
        raise ValueError("expected a public work URL from Douyin, Kuaishou, Xiaohongshu or Bilibili")
    attempts, works, targets = [], [], dict.fromkeys(urls, "")
    opencli = command("opencli") if use_browser else []
    native_skipped = set()
    if query:
        with ThreadPoolExecutor(max_workers=len(platforms)) as pool:
            for platform, (rows, route, reason) in zip(platforms, pool.map(lambda p: keyword_search(p, query, limit), platforms)):
                attempts.append({"platform": platform, "route": route, "query": query,
                                 "status": "found" if rows else ("unavailable" if route == "unavailable" else "no_match"),
                                 "count": len(rows), "native_issue": reason, "checked_at": now(),
                                 **({"reason": reason} if reason else {})})
                for row in rows[:limit]:
                    targets.setdefault(row["url"], row["title"])
        if opencli:
            for platform in platforms:
                try:
                    rows, state = creator_opencli.site_search(opencli, platform, query, limit)
                    attempts.append({"platform": platform, "route": "opencli", "query": query,
                                     "status": state, "count": len(rows)})
                    for row in rows:
                        targets.setdefault(row["url"], row["title"])
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    native_skipped.add(platform)
                    attempts.append({"platform": platform, "route": "opencli", "query": query,
                                     "status": "unavailable", "count": 0, "reason": str(exc)[:180]})
    browser_urls = []
    for url, title in targets.items():
        plat, ident = identify(url)
        if plat == "bilibili":
            work = bili_work(url, ident)
        elif opencli and plat not in native_skipped and plat in {"douyin", "xiaohongshu"}:
            work = creator_opencli.detail(opencli, url)
        else:
            work = post(plat, url, ident, title)
        if not work["title"]:
            work["title"] = title
        if plat != "bilibili" or not work["author_id"]:
            browser_urls.append(url)
            mark(work, "page", "awaiting_original")
        works.append(work)
    cmd = command("playwright") if use_browser else []
    if cmd and (query or browser_urls):
        payload = {"query": query, "limit": limit, "platforms": platforms if query else [],
                   "works": browser_urls, "cdp": cdp}
        try:
            result = subprocess.run(cmd, input=json.dumps(payload), capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=60 + (len(browser_urls) + (len(platforms) * (limit + 1) if query else 0)) * 40)
            if result.returncode:
                raise ValueError(result.stderr.strip()[:220] or "browser worker failed")
            reply = json.loads(result.stdout)
            attempts.extend(reply["coverage"])
            for discovered in reply["works"]:
                if discovered["platform"] == "bilibili" and not any(
                    w["platform"] == "bilibili" and w["work_id"] == discovered["work_id"] for w in works
                ):
                    works.append(bili_work(discovered["url"], discovered["work_id"]))
            works.extend(reply["works"])
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            attempts.append({"platform": "browser", "route": "browser_search", "status": "unavailable",
                             "reason": str(exc)[:220], "count": 0})
    elif query or browser_urls:
        attempts.append({"platform": "browser", "route": "browser_search",
                         "status": "not_configured" if use_browser else "not_requested", "count": 0})
    works = combine(works)
    if captions:
        target = next(w for w in works if identify(urls[0]) == (w["platform"], w["work_id"]))
        add_captions(target, captions)
    follow_up = []
    if query:
        for platform in platforms:
            if not any(w["platform"] == platform and (w["repo_mentions"] or w["name_leads"]) for w in works):
                follow_up.append({"platform": platform, "site_search": SEARCH_PAGES[platform].format(quote(query, safe="")),
                                  "web_query": f'site:{HOSTS[platform]} {query} ("github.com" OR "仓库" OR "置顶评论")'})
    return {"query": query, "checked_at": now(), "works": works, "coverage": attempts, "follow_up": follow_up}
