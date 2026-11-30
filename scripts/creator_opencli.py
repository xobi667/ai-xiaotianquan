"""Read-only OpenCLI routes for public creator works (optional browser Bridge)."""
import json
import subprocess
from pathlib import Path

from creators import identify, mark, observe, post, utc_date


def invoke(cmd, args):
    result = subprocess.run([*cmd, *args, "-f", "json"], cwd=Path.home(), capture_output=True,
                            encoding="utf-8", errors="replace", timeout=25, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise ValueError(f"OpenCLI exit {result.returncode}; check Browser Bridge and platform login")
    data = json.loads(result.stdout)
    if isinstance(data, dict):
        if data.get("ok") is False:
            raise ValueError("OpenCLI reported an unavailable platform session")
        data = data.get("data", data)
    return data


def rows(data):
    if isinstance(data, dict):
        for key in ("rows", "items", "results"):
            if isinstance(data.get(key), list):
                return data[key]
        return [data]
    return data if isinstance(data, list) else []


def site_search(cmd, platform, query, limit):
    registry = invoke(cmd, ["list", "search", "--site", platform])
    commands = registry.get("commands", []) if isinstance(registry, dict) else rows(registry)
    if not any(r.get("command") == f"{platform} search" and r.get("access") == "read" for r in commands):
        return [], "adapter_not_listed"
    picked = []
    for r in rows(invoke(cmd, [platform, "search", query, "--limit", str(limit)])):
        if identify(r.get("url"))[0] == platform:
            picked.append({"url": r["url"], "title": r.get("title") or r.get("desc") or ""})
    return picked[:limit], "found" if picked else "no_match"


def detail(cmd, url):
    platform, ident = identify(url)
    work = post(platform, url, ident)
    try:
        if platform == "douyin":
            data = rows(invoke(cmd, ["douyin", "detail", url]))
            v = next((r for r in data if str(r.get("aweme_id")) == ident), {})
            if not v.get("desc"):
                raise ValueError("work detail missing")
            uid = v.get("author_sec_uid")
            work.update(title=v["desc"], author=v.get("author"), author_id=uid,
                        profile_url=f"https://www.douyin.com/user/{uid}" if uid else None,
                        likes=v.get("digg"), comments=v.get("comment"), date=utc_date(v.get("created")))
            observe(work, "description", v["desc"])
            mark(work, "description", "read")
        elif platform == "xiaohongshu":
            v = {r["field"]: r.get("value") for r in rows(invoke(cmd, ["xiaohongshu", "note", url])) if "field" in r}
            if not (v.get("title") or v.get("desc") or v.get("description")):
                raise ValueError("note detail missing")
            work.update(title=v.get("title", ""), author=v.get("author"), likes=v.get("likes"), comments=v.get("comments"))
            observe(work, "title", work["title"])
            observe(work, "description", v.get("description") or v.get("desc"))
            mark(work, "description", "read")
            for r in rows(invoke(cmd, ["xiaohongshu", "comments", url, "--with-replies", "--limit", "20"])):
                observe(work, "comment", r.get("text"))
            mark(work, "comments", "read_sample")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        mark(work, "opencli", "unavailable", str(exc)[:180])
    return work
