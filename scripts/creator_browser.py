"""Read visible search cards, creator profiles and work pages using a normal Chromium session."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, quote, urlsplit

from creators import HOSTS, SEARCH_PAGES, identify, mark, observe, post, share_url


def card_url(url, platform):
    site, _ = identify(url)
    if site == platform:
        return url
    p = urlsplit(url)
    if platform == "douyin" and (p.hostname or "").endswith(".douyin.com"):
        modal = parse_qs(p.query).get("modal_id", [""])[0]
        if modal.isdigit():
            return "https://www.douyin.com/video/" + modal
    return ""


def gate(page):
    text = (page.locator("body").inner_text(timeout=4000) or "")[:5000]
    text = page.title() + "\n" + text
    if re.search(r"安全验证|完成验证|滑动验证|访问过于频繁|验证码|verify you are human", text, re.I):
        return "verification_required"
    if re.search(r"安全限制|当前网络存在风险|访问受限", text):
        return "access_restricted"
    if '"error_msg"' in text and '"result"' in text:
        return "platform_error_response"
    if re.search(r"登录后(即可|查看|搜索|才能)|请先登录|登录查看更多|log in to (see|continue)", text, re.I):
        return "login_required"
    return "no_visible_results"


def cards(page, platform, query, limit):
    page.goto(SEARCH_PAGES[platform].format(quote(query, safe="")), wait_until="domcontentloaded", timeout=18000)
    picked = {}
    for attempt in range(5):
        anchors = page.locator("a[href]").evaluate_all(
            "(nodes) => nodes.map(a => [a.href, (a.innerText || a.getAttribute('aria-label') || a.title || '').trim().slice(0,180)])")
        for url, title in anchors:
            resolved = card_url(url, platform)
            if resolved:
                key = identify(resolved)[1]
                if key not in picked or not picked[key]["title"]:
                    picked[key] = {"url": resolved, "title": title}
        if len(picked) >= limit:
            break
        page.wait_for_timeout(1000)
        if attempt == 2:
            page.mouse.wheel(0, 800)
    return list(picked.values())[:limit], "found" if picked else gate(page)


# Only read elements from the work, its visible comment list and its author.
# Restrict selectors to content elements to avoid treating recommendations as the author's words.
SNAPSHOT = r"""() => {
  function node(selectors) {
    for (const s of selectors) { const e = document.querySelector(s); if (e) return e; }
  }
  function text(el) { return (el?.innerText || el?.getAttribute('content') || '').trim(); }
  function withLinks(el) {
    if (!el) return '';
    return [text(el), ...Array.from(el.querySelectorAll('a[href]'), a => a.href)].join(' ');
  }
  const title = node(['#detail-title','[data-e2e="video-desc"]','h1','meta[property="og:title"]']);
  const desc = node(['#detail-desc','[data-e2e="detail-video-info"] h1','[data-e2e="video-desc"]','.video-info-detail .desc-info-text',
                     '.short-video-info .caption','.note-content .desc','meta[property="og:description"]','meta[name="description"]']);
  const bylines = Array.from(document.querySelectorAll('[data-e2e="user-info"] a[href*="/user/"]'));
  const author = bylines.find(a=>text(a)) || node(['.author-container .username','.author-wrapper a[href*="/user/"]',
                       '.author-container a[href*="/profile/"]','.user-info a[href*="/profile/"]']) || bylines[0];
  const commentSelector='[data-e2e="comment-item"],.parent-comment .comment-item,.comment-list .comment-item,.comment-item-container';
  const comments = Array.from(document.querySelectorAll(commentSelector)).filter(e=>e.offsetHeight).slice(0,35).map(e=>{
    const local = el=>el.closest(commentSelector)===e;
    const label=Array.from(e.querySelectorAll('span,small,label')).filter(local).map(el=>text(el));
    const writer=Array.from(e.querySelectorAll('a[href*="/user/"],a[href*="/profile/"]')).find(local);
    const owner=author?.closest('a[href]')?.href;
    const body=Array.from(e.querySelectorAll('.content,.comment-content,[data-e2e="comment-level-1"]')).find(local);
    const fallback=e.cloneNode(true);
    for(const child of fallback.querySelectorAll(commentSelector))child.remove();
    return {text:body?withLinks(body):[(fallback.textContent||''),...Array.from(fallback.querySelectorAll('a[href]'),a=>a.href)].join(' '),
            pinned:label.includes('置顶'),author:(owner && writer && writer.href.split('?')[0]===owner.split('?')[0]) || label.includes('作者') || label.includes('UP主'),
            id:e.getAttribute('data-comment-id') || ''};
  });
  const replies = node(['[data-e2e="feed-comment-icon"]','[data-e2e="detail-comment-count"]','.interact-container .chat-wrapper .count','.video-comment .count']);
  const likes = node(['[data-e2e="video-player-digg"]','[data-e2e="detail-like-count"]','.interact-container .like-wrapper .count','.video-like .count']);
  const authorBlock = text(node(['[data-e2e="user-info"]']));
  const followers = authorBlock.match(/粉丝\s*([\d.,万亿kKmM]+)/)?.[1] || '';
  const published = text(node(['[data-e2e="detail-video-publish-time"]','.publish-time','time']));
  const subtitles=[];
  for (const video of document.querySelectorAll('video'))
    for (const track of (video.textTracks || []))
      for (const cue of Array.from(track.cues || []).slice(0,3000)) subtitles.push([cue.startTime,cue.text]);
  const authorName = text(author) || (authorBlock.includes('粉丝') ? authorBlock.split('粉丝')[0].trim() : '');
  return {title:text(title), description:withLinks(desc), author:authorName,followers,published,
          profile:author?.closest('a[href]')?.href || '', likes:text(likes),comments_count:text(replies),comments,subtitles};
}"""


def read_work(context, url):
    platform, ident = identify(url)
    work = post(platform, url, ident)
    page = context.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        try:
            page.wait_for_selector('#detail-desc,[data-e2e="detail-video-info"],[data-e2e="video-desc"],h1,.note-content,.short-video-info',
                                   state="attached", timeout=5500)
        except Exception:
            pass
        if platform == "douyin":
            try:
                page.locator('[data-e2e="user-info"] a[href*="/user/"]').first.wait_for(state="attached", timeout=4500)
                page.locator('[data-e2e="comment-item"]').first.wait_for(state="attached", timeout=3500)
            except Exception:
                pass
        # Open only read-only disclosure controls on the work and relevant public threads.
        for scope, label in [('[data-e2e="detail-video-info"]', r'^展开$'),
                             ('[data-e2e="comment-item"],.comment-item', r'^展开\s*\d+\s*条回复$')]:
            matches = page.locator(scope)
            if "comment" in scope:
                matches = matches.filter(has_text=re.compile("仓库|地址|源码|链接|GitHub", re.I))
            for control in matches.get_by_text(re.compile(label)).all()[:3]:
                try:
                    if control.is_visible():
                        control.click(timeout=1000)
                        page.wait_for_timeout(350)
                except Exception:
                    continue
        snapshot = page.evaluate(SNAPSHOT)
        if not (snapshot["description"] or snapshot["title"]):
            mark(work, "work", gate(page))
            return work
        if snapshot["title"] in {"抖音", "小红书", "快手", "哔哩哔哩"} and not snapshot["author"]:
            mark(work, "work", gate(page))
            return work
        published = re.search(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", snapshot["published"])
        work.update(title=snapshot["title"], author=snapshot["author"] or None,
                    followers=snapshot["followers"] or None, date=published[0] if published else None,
                    likes=snapshot["likes"] or None, comments=snapshot["comments_count"] or None)
        profile = share_url(snapshot["profile"])
        host = urlsplit(profile).hostname or ""
        if host == HOSTS[platform] or host.endswith("." + HOSTS[platform]):
            work["profile_url"] = profile
            work["author_id"] = urlsplit(profile).path.rstrip("/").split("/")[-1]
        for section in ("title", "description"):
            observe(work, section, snapshot[section])
        mark(work, "description", "read" if snapshot["description"] else "not_visible")
        for comment in snapshot["comments"]:
            section = ("pinned_author_comment" if comment["pinned"] and comment["author"] else
                       "pinned_comment" if comment["pinned"] else "author_comment" if comment["author"] else "comment")
            observe(work, section, comment["text"], comment_id=comment["id"] or None)
        mark(work, "comments", "read_sample" if snapshot["comments"] else "not_visible")
        for moment, text in snapshot["subtitles"]:
            observe(work, "subtitle", text, at=moment)
        mark(work, "subtitle", "read" if snapshot["subtitles"] else "no_visible_track")
        if work["profile_url"]:
            try:
                page.goto(profile, wait_until="domcontentloaded", timeout=12000)
                info = page.locator('[data-e2e="user-info-sign"],.user-desc,.user-description,.personal-desc,.user-info .desc').first
                info.wait_for(state="visible", timeout=3000)
                observe(work, "profile", info.evaluate("(e) => [e.innerText,...Array.from(e.querySelectorAll('a[href]'),a=>a.href)].join(' ')"), profile)
                fans = page.locator('[data-e2e="user-info-fans"],.user-interactions .fans .count').first
                if fans.count():
                    work["followers"] = fans.inner_text(timeout=1000).strip() or None
                mark(work, "profile", "read")
            except Exception:
                mark(work, "profile", "not_visible")
    except Exception as exc:
        mark(work, "work", "unavailable", type(exc).__name__)
    finally:
        page.close()
    return work


def run(job):
    from playwright.sync_api import sync_playwright
    works, attempts = [], []
    endpoint = job.get("cdp")
    if endpoint:
        p = urlsplit(endpoint)
        if p.scheme not in {"http", "https"} or p.hostname not in {"localhost", "127.0.0.1", "::1"} or p.username or p.password:
            raise ValueError("CDP must be a local browser endpoint")
    with sync_playwright() as pw:
        if endpoint:
            browser = pw.chromium.connect_over_cdp(endpoint, timeout=10000)
            context = browser.contexts[0]
        else:
            browser = None
            for channel in [None, "msedge", "chrome"]:
                try:
                    browser = pw.chromium.launch(channel=channel, headless=True, timeout=8000)
                    break
                except Exception:
                    continue
            if browser is None:
                raise ValueError("no local Chromium browser found")
            context = browser.new_context()
        try:
            for url in job.get("works", []):
                works.append(read_work(context, url))
            for platform in job.get("platforms", []):
                search_page = context.new_page()
                try:
                    found, state = cards(search_page, platform, job["query"], job["limit"])
                    attempts.append({"platform": platform, "route": "browser_search", "status": state,
                                     "query": job["query"], "count": len(found)})
                    for card in found:
                        w = read_work(context, card["url"])
                        w["title"] = w["title"] or card["title"]
                        works.append(w)
                except Exception as exc:
                    attempts.append({"platform": platform, "route": "browser_search", "status": "unavailable",
                                     "query": job["query"], "count": 0, "reason": type(exc).__name__})
                finally:
                    search_page.close()
        finally:
            if not endpoint:
                browser.close()
    return {"works": works, "coverage": attempts}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(run(json.loads(sys.stdin.buffer.read().decode("utf-8"))), ensure_ascii=False))
    except Exception as exc:
        sys.exit("creator browser: " + str(exc)[:260])
