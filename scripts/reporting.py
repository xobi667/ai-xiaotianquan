"""Render a human-reviewed shortlist. Search hits alone cannot enter this table."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import re
from urllib.parse import quote, urlsplit

from sources import canonical
from creators import share_url

LEVELS = {"docs": "文档已核对", "source": "源码已核对", "tested": "已实测"}


def cell(value):
    if value is None or value == "":
        return "未知"
    return " ".join(str(value).split()).replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")


def link(label, url):
    fragment = urlsplit(url).fragment if isinstance(url, str) and canonical(url) else ""
    url = share_url(url)
    safe_label = cell(label).replace("[", "\\[").replace("]", "\\]")
    if not url:
        return safe_label
    target = quote(url + ("#" + fragment if fragment else ""), safe=":/?#%=@!$&'*+,;~-._")
    return f"[{safe_label}]({target})"


def number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([万亿kKmM]?)", str(value).strip().replace(",", ""))
    if not match:
        return -1
    return float(match[1]) * {"": 1, "万": 10000, "亿": 100000000, "k": 1000, "m": 1000000}[match[2].lower()]


def rank_key(p, requirements):
    coverage = sum(bool(canonical(p.get("features", {}).get(r))) for r in requirements)
    level = list(LEVELS).index(p["level"])
    try:
        updated = date.fromisoformat(str(p.get("updated", ""))[:10]).toordinal()
    except ValueError:
        updated = 0
    return (-coverage, -level, -{"ready": 2, "adapt": 1}.get(p.get("integration"), 0),
            -updated, -number(p.get("stars")), p["name"].casefold())


def project_url(p):
    if canonical(p.get("upstream_url")) and canonical(p.get("mirror_evidence")):
        return canonical(p["upstream_url"])
    return canonical(p.get("url"))


def reason_to_hold(p, requirements):
    if p.get("risk") in {"malicious", "hold"}:
        return p.get("risk_note") or "存在待处理风险"
    if any(a.get("status") == "malicious" for a in p.get("audits", [])):
        return "该版本命中恶意软件通告"
    if not p.get("risk_note") or not canonical(p.get("risk_evidence")):
        return "缺少上游来源或安装入口的核对证据"
    if not any(canonical(p.get("features", {}).get(r)) for r in requirements):
        return "没有必备功能的原始证据"
    if p.get("level") not in LEVELS or not p.get("why") or not p.get("limitation"):
        return "缺少验证级别、适用理由或使用限制"
    if p["level"] == "tested" and not p.get("test"):
        return "缺少实际执行的用例与结果"
    return ""


def risk_text(p):
    states = [a.get("status") for a in p.get("audits", [])]
    if "known_vulnerability" in states:
        status = "有已知漏洞，见通告"
    elif "incomplete" in states:
        status = "通告查询不完整"
    elif "no_listed_record" in states:
        status = "已查范围内无记录"
    else:
        status = "仅核对静态证据"
    return status + "，" + link(p["risk_note"], p["risk_evidence"])


def table(lines, labels, rows):
    lines.extend(["", "| " + " | ".join(labels) + " |", "| " + " | ".join(["---"] * len(labels)) + " |"])
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    lines.append("")


def report(data):
    needs = list(dict.fromkeys(data.get("requirements", [])))
    if not data.get("topic") or not needs:
        raise ValueError("review needs a topic and a nonempty requirements list")
    rows = data.get("projects", [])
    excluded, groups = [], defaultdict(list)
    for p in rows:
        if not project_url(p) or not p.get("name"):
            raise ValueError("every reviewed project needs a name and a public URL")
        for a in p.get("audits", []):
            coordinates = []
            if a.get("commit"):
                coordinates.append(p.get("commit") == a["commit"])
            if a.get("package"):
                coordinates.append(all(a.get(k) and p.get(k) == a[k] for k in ("ecosystem", "package", "version")))
            if not coordinates or not all(coordinates):
                raise ValueError(f"audit identifies a different package/version or commit for {p['name']}")
        groups[(project_url(p), p.get("version") or p.get("commit") or "")].append(p)
    shortlisted = {}
    for (url, version), variants in groups.items():
        dangerous = next((p for p in variants if p.get("risk") in {"malicious", "hold"} or
                          any(a.get("status") == "malicious" for a in p.get("audits", []))), None)
        if dangerous:
            excluded.append((dangerous, reason_to_hold(dangerous, needs)))
            continue
        eligible = [p for p in variants if not reason_to_hold(p, needs)]
        if not eligible:
            excluded.append((variants[0], reason_to_hold(variants[0], needs)))
            continue
        best = min(eligible, key=lambda p: rank_key(p, needs))
        if url not in shortlisted or rank_key(best, needs) < rank_key(shortlisted[url], needs):
            shortlisted[url] = best
    ranked = sorted(shortlisted.values(), key=lambda p: rank_key(p, needs))
    lines = ["# " + cell(data["topic"]), "", "查询日期 " + cell(data.get("checked_at")),
             "", f"核对了 {len(groups)} 个项目或版本，{len(ranked)} 个独立项目入榜。"]
    project_rows = []
    for i, p in enumerate(ranked, 1):
        features = "、".join(link(r, p["features"][r]) for r in needs if canonical(p.get("features", {}).get(r)))
        missing = [r for r in needs if not canonical(p.get("features", {}).get(r))]
        caveat = cell(p["limitation"]) + ("。待核对 " + cell("、".join(missing)) if missing else "")
        title = link(p["name"], project_url(p))
        if canonical(p.get("skill_url")):
            title += " · " + link("SKILL.md", p["skill_url"])
        if p.get("version") or p.get("commit"):
            title += " " + cell(p.get("version") or p.get("commit"))
        project_rows.append([str(i), title, cell(p["why"]) + "。" + features, caveat,
                             cell(p.get("stars")), cell(p.get("updated")),
                             cell(p.get("license")), LEVELS[p["level"]], risk_text(p)])
    headers = ["排名", "项目", "匹配与证据", "限制", "Star", "更新", "许可证", "验证", "风险核查"]
    if ranked:
        lines.extend(["", "## 项目综合榜"])
        table(lines, headers, project_rows[:10])
        if len(ranked) > 10:
            lines.append("## 其余合格项目")
            table(lines, headers, project_rows[10:])
    niche = [p for p in ranked if p.get("niche_reason")]
    if niche:
        lines.extend(["", "## 小众精选", ""])
        lines.extend("- " + link(p["name"], project_url(p)) + "　" + cell(p["niche_reason"]) for p in niche)
    tested = [p for p in ranked if p.get("level") == "tested"]
    if tested:
        lines.extend(["", "## 实测记录", ""])
        lines.extend("- " + cell(p["name"]) + "　" + cell(p["test"]) for p in tested)
    posts = defaultdict(dict)
    for p in data.get("posts", []):
        url = canonical(p.get("url"))
        if url and p.get("feedback") and p.get("platform"):
            posts[p["platform"]][url] = p
    for w in data.get("creator_works", []):
        mentions = w.get("repo_mentions", [])
        names = w.get("name_leads", [])
        links = w.get("link_leads", [])
        hints = w.get("locator_hints", [])
        if not (mentions or names or links or hints):
            continue
        proof = []
        labels = {"description":"作品简介", "title":"标题", "comment":"读者评论", "author_comment":"作者评论",
                  "pinned_author_comment":"作者置顶评论", "pinned_comment":"置顶评论", "profile":"作者主页",
                  "subtitle":"公开字幕", "provided_subtitle":"提供的字幕"}
        for m in mentions:
            section = labels.get(m["section"], m["section"])
            moment = m.get("timestamp_s")
            if moment is not None:
                section += f" {moment:g}s"
            if m.get("comment_id"):
                section += " #" + str(m["comment_id"])
            proof.append(link(section, m.get("source")) + " → " + link(m["repository"].split("://")[-1], m["repository"]))
        for hint in names:
            proof.append("待核对名称 " + cell(hint["name"]) + "（" + labels.get(hint["section"], hint["section"]) + "）")
        for lead in links:
            source = link(labels.get(lead["section"], lead["section"]), lead.get("source"))
            proof.append(source + "提供的待核外链 " + link(urlsplit(lead["url"]).netloc, lead["url"]))
        if not mentions:
            for place in dict.fromkeys(h["location"] for h in hints):
                proof.append("作品指向" + cell(place) + "，仓库仍待核实")
        key = canonical(w["url"])
        original = posts[w["platform"]].get(key, {})
        merged = {**original, **{k: v for k, v in w.items() if v is not None}}
        merged["feedback"] = "。".join(filter(None, [original.get("feedback"), *proof]))
        posts[w["platform"]][key] = merged
    for platform, originals in sorted(posts.items()):
        lines.extend(["", "## " + cell(platform) + " 讨论帖"])
        ordered = sorted(originals.values(), key=lambda p: (-max(number(p.get("likes")), number(p.get("votes"))),
                                                             -number(p.get("comments")), p.get("title", "")))
        table(lines, ["原帖", "作者与公开 ID", "粉丝", "发布日期", "点赞", "投票/得分", "评论", "采集时间", "反馈与项目线索"], [
            [link((p.get("title") or "原帖")[:90], p["url"]), link(p.get("author") or "未知", p.get("profile_url")) +
             (" · " + cell(p["author_id"]) if p.get("author_id") else ""), cell(p.get("followers")),
             cell(p.get("date")), cell(p.get("likes")), cell(p.get("votes")), cell(p.get("comments")),
             cell(p.get("checked_at", data.get("checked_at"))), cell(p["feedback"])] for p in ordered])
    if excluded:
        lines.extend(["", "## 排除或待核实", ""])
        lines.extend("- " + link(p["name"], project_url(p)) + " " + cell(p.get("version") or "") +
                     "　" + cell(why) for p, why in excluded)
    notices = {f["url"]: f.get("id", "通告") for p in rows for a in p.get("audits", [])
               for f in a.get("findings", []) if canonical(f.get("url"))}
    if notices:
        lines.extend(["", "通告依据　" + " · ".join(link(label, url) for url, label in notices.items())])
    lines.extend(["", "## 搜索覆盖"])
    coverage = defaultdict(list)
    for entry in data.get("coverage", []):
        label = cell(entry.get("status"))
        if entry.get("reason"):
            label += " (" + cell(entry["reason"]) + ")"
        coverage[(cell(entry.get("platform")), cell(entry.get("route")))].append(label)
    if coverage:
        table(lines, ["平台", "方式", "各次查询状态"], [
            [platform, route, "、".join(dict.fromkeys(statuses))]
            for (platform, route), statuses in sorted(coverage.items())])
    else:
        lines.extend(["", "未提供检索记录。"])
    return "\n".join(lines).strip() + "\n"
