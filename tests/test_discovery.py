import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from advisories import audit
from creators import add_captions, combine, import_export, keyword_search, observe, post, share_url
from engines import REGISTRY, engine_jobs, parse_output, private_env
from reporting import number, report
from sources import canonical, item, merge_rows, scan_platform


def candidate(name, stars, features, **overrides):
    url = "https://github.com/example/" + name
    return {"name": name, "url": url, "features": {f: url + "/blob/main/source.py" for f in features},
            "level": "source", "stars": stars, "why": "verified in source", "limitation": "needs adaptation",
            "risk_note": "installation reviewed", "risk_evidence": url + "/releases", **overrides}


class DiscoveryTests(unittest.TestCase):
    def test_missing_native_can_still_find_public_result(self):
        with patch.dict("sources.NATIVE", {"github": lambda *args: (_ for _ in ()).throw(TimeoutError())}), \
             patch("sources.public_index", return_value=[item("found", "https://github.com/org/r", "lead")]):
            rows, coverage = scan_platform("github", ["term"], 3)
        self.assertEqual([r["status"] for r in coverage], ["unavailable", "found"])
        self.assertEqual(rows[0][2], "public_index")

    def test_mirrors_do_not_conflate_different_skills(self):
        a = item("first", "https://www.github.com/User/Repo.git?utm_source=foo", "lead", summary="index")
        b = item("real", "https://github.com/user/repo", "project", summary="author", stars=0)
        sk = item("skill", "https://github.com/user/repo/blob/main/skills/a/SKILL.md", "skill")
        rows = merge_rows([(a,"web","public_index","词"), (b,"github","native","term"), (sk,"skills","native","term")])
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0]["summary"], rows[0]["stars"], len(rows[0]["origins"])), ("author", 0, 2))
        self.assertFalse(canonical("javascript:alert(1)"))

    def test_low_star_pass_keeps_the_unrestricted_results(self):
        def results(query, limit):
            name = "small" if "stars:<100" in query else "popular"
            return [item(name, "https://github.com/owner/" + name, "project")]
        with patch.dict("sources.NATIVE", {"github": results}):
            hits, attempts = scan_platform("github", ["video trimmer"], 2)
        self.assertEqual([r[0]["title"] for r in hits], ["popular", "small"])
        self.assertEqual([a["route"] for a in attempts], ["native", "native_low_stars"])

    def test_registry_and_free_adapters(self):
        self.assertEqual(len(REGISTRY), 13)
        self.assertTrue(all(len(s["revision"]) == 40 for s in REGISTRY.values()))
        self.assertIn("general", engine_jobs("union-search", "x", 1)[0][1])
        self.assertNotIn("api", engine_jobs("union-search", "x", 1)[0][1])
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-only", "LAST30DAYS_API_KEY": "test-only"}):
            env = private_env("private-home")
            self.assertNotIn("OPENAI_API_KEY", env)
            self.assertNotIn("LAST30DAYS_API_KEY", env)
            self.assertEqual(env["HOME"], "private-home")

    def test_engine_degraded_results_and_skills(self):
        data = {"ok": False, "data": {"final_items": [{"title":"example", "url":"https://example.com/a"}],
                                      "channels":[{"status":"unavailable"}]}}
        rows, channels = parse_output("union-search", json.dumps(data))
        self.assertEqual((len(rows), channels[0]["status"]), (1, "unavailable"))
        rows, _ = parse_output("skills", "title\n└ https://skills.sh/a/b/c\n")
        self.assertEqual(rows[0]["url"], "https://skills.sh/a/b/c")


class RiskAndRankingTests(unittest.TestCase):
    def test_explicit_malware_query_and_partial_coverage(self):
        calls = []
        def fake(url, params=None, **kwargs):
            calls.append(params)
            if not params:
                return {"vulns": [{"id": "MAL-FAKE-1", "withdrawn": "2022-01-01"}]}
            if params["type"] == "malware":
                return [{"ghsa_id":"GHSA-fixture","html_url":"https://example.org/a"}]
            raise TimeoutError()
        with patch("advisories.get_json", side_effect=fake):
            result = audit("PyPI","fixture","1.0")
        self.assertEqual(result["status"], "malicious")
        self.assertEqual(calls[1]["affects"], "fixture@1.0")
        self.assertTrue(any(c["status"] == "unavailable" for c in result["checks"]))

    def test_unknown_audit_never_means_clean(self):
        with patch("advisories.get_json", side_effect=TimeoutError()):
            self.assertEqual(audit(commit="a"*40)["status"], "incomplete")
        with self.assertRaises(ValueError):
            audit("PyPI", "fixture")

    def test_quality_over_stars_and_version_specific_quarantine(self):
        minor = candidate("tiny", 1, ["cut", "join"], niche_reason="both functions")
        popular = candidate("big", 50000, ["cut"])
        affected = candidate("tiny", 12, ["cut"], version="1", package="tiny", ecosystem="npm",
                             audits=[{"status":"malicious", "package":"tiny", "ecosystem":"npm", "version":"1"}])
        duplicate = candidate("tiny", 12, ["cut","join"], version="1")
        minor["version"] = "2"
        text = report({"topic":"edit", "requirements":["cut","join"], "projects":[popular, affected, duplicate, minor]})
        self.assertIn("| 1 | [tiny]", text)
        self.assertIn("| 2 | [big]", text)
        self.assertIn("命中恶意软件通告", text)
        self.assertIn("小众精选", text)
        self.assertIn("2 个独立项目", text)

    def test_mismatched_audit_is_rejected(self):
        a = candidate("a", 1, ["cut"], package="a", ecosystem="npm", version="2",
                      audits=[{"package":"a", "ecosystem":"npm", "version":"1", "status":"malicious"}])
        with self.assertRaises(ValueError):
            report({"topic":"cut", "requirements":["cut"], "projects":[a]})
        a["commit"] = "f" * 40
        a["audits"][0]["commit"] = a["commit"]
        with self.assertRaises(ValueError):
            report({"topic":"cut", "requirements":["cut"], "projects":[a]})

    def test_metrics_do_not_turn_unknown_into_zero(self):
        self.assertEqual(number("3.8万"),38000)
        self.assertEqual(number("未知"),-1)
        self.assertEqual(number("0"),0)


class CreatorTests(unittest.TestCase):
    def test_keyword_search_handles_index_error_and_empty_native_results(self):
        with patch("sources.request", return_value=b"<!doctype html><html>"):
            hits, route, detail = keyword_search("douyin", "剪辑", 1)
        self.assertEqual((hits, route), ([], "unavailable"))
        self.assertIn("RSS", detail)
        origin = {"url": "https://www.bilibili.com/video/BV12345", "title": "剪辑"}
        with patch("creators.bili_api", return_value={"result": []}), patch("creators.public_index", return_value=[origin]):
            self.assertEqual(keyword_search("bilibili", "剪辑", 1), ([origin], "public_index", "no_match"))

    def test_preserve_unresolved_creator_hint_and_external_link(self):
        url = "https://www.douyin.com/video/12345"
        old = post("douyin", url, "12345", "旧记录")
        del old["locator_hints"]
        current = post("douyin", url, "12345")
        observe(current, "description", "仓库名在置顶评论。资料 https://example.org/read")
        works = combine([old, current])
        self.assertEqual(works[0]["repo_mentions"], [])
        text = report({"topic": "剪辑", "requirements": ["剪辑"], "creator_works": works})
        self.assertIn("置顶评论，仓库仍待核实", text)
        self.assertIn("https://example.org/read", text)
        self.assertIn(works[0]["checked_at"], text)

    def test_repositories_names_and_authorship(self):
        w = post("douyin", "https://www.douyin.com/video/12345", "12345")
        observe(w, "comment", "项目地址https://github.com/author/project/releases。还有 other/small-tool", comment_id="42")
        observe(w, "subtitle", "开源工具 DemoCut", at=38)
        self.assertEqual(w["repo_mentions"][0]["repository"], "https://github.com/author/project")
        self.assertEqual(w["repo_mentions"][0]["section"], "comment")
        self.assertEqual(w["repo_mentions"][0]["comment_id"], "42")
        self.assertIn("other/small-tool", [r["name"] for r in w["name_leads"]])
        self.assertEqual(w["name_leads"][-1]["timestamp_s"], 38)
        self.assertNotIn("secret", share_url("https://www.xiaohongshu.com/explore/abc?xsec_token=secret"))

    def test_import_jsonl_joins_by_work_id_and_keeps_hash_anonymous(self):
        with tempfile.TemporaryDirectory() as tmp:
            works, comments = Path(tmp)/"works.json", Path(tmp)/"comments.jsonl"
            works.write_text(json.dumps([{"aweme_id":"12345","nickname":"Author","creator_hash":"abc","liked_count":"0"}]),"utf8")
            comments.write_text("\n".join(json.dumps({"aweme_id":wid, "comment_id":cid, "content":body}) for wid,cid,body in [
                ("12345","14","repo https://github.com/fixture/small"),("99999","15","https://github.com/fixture/other")]),"utf8")
            w = import_export("douyin",[works],[comments])[0]
            self.assertIsNone(w["author_id"])
            self.assertEqual(w["likes"], "0")
            self.assertEqual([(r["repository"],r["comment_id"]) for r in w["repo_mentions"]],
                             [("https://github.com/fixture/small","14")])
            report_text = report({"topic":"feedback", "requirements":["cut"], "creator_works":[w]})
            self.assertIn("Author", report_text)
            self.assertIn("#14", report_text)

    def test_subtitle_provenance_and_login_status(self):
        w = post("bilibili","https://www.bilibili.com/video/BV123","BV123")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"captions.vtt"
            path.write_text("WEBVTT\n\n00:25.500 --> 00:28.000\nGitHub 点 com 斜杠 author 斜杠 repo\n","utf8")
            add_captions(w,path)
        self.assertEqual(w["repo_mentions"][0]["timestamp_s"],25.5)
        self.assertEqual(w["repo_mentions"][0]["repository"],"https://github.com/author/repo")
        empty=post("bilibili",w["url"],"BV123")
        empty["coverage"]=[{"section":"page","status":"awaiting_original"}]
        result=combine([empty,w])
        self.assertTrue(all(c["status"]!="awaiting_original" for c in result[0]["coverage"]))


if __name__ == "__main__":
    unittest.main()
