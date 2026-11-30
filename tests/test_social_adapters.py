import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import creator_opencli
from creator_browser import SNAPSHOT


class SocialAdapterTests(unittest.TestCase):
    def test_discover_read_only_keyword_command(self):
        with patch.object(creator_opencli, "invoke", side_effect=[
                {"commands":[{"command":"douyin search", "access":"read"}]},
                [{"desc":"开源作品", "url":"https://www.douyin.com/video/1234"}]]) as rpc:
            works, state = creator_opencli.site_search(["opencli"],"douyin","无损剪辑",1)
        self.assertEqual(state, "found")
        self.assertEqual(works[0]["title"], "开源作品")
        self.assertEqual(rpc.call_args_list[-1].args[1],["douyin","search","无损剪辑","--limit","1"])

    def test_missing_keyword_adapter_falls_back(self):
        with patch.object(creator_opencli, "invoke", return_value={"commands":[{"command":"douyin hashtag", "access":"read"}]}) as rpc:
            works, status = creator_opencli.site_search(["opencli"],"douyin","q",3)
        self.assertEqual((works,status,rpc.call_count),([], "adapter_not_listed", 1))

    def test_do_not_attribute_a_different_work(self):
        with patch.object(creator_opencli, "invoke",return_value=[{"aweme_id":"987","desc":"wrong"}]):
            work=creator_opencli.detail(["opencli"],"https://www.douyin.com/video/1234")
        self.assertIsNone(work["author"])
        self.assertIn("unavailable", [r["status"] for r in work["coverage"]])

    @unittest.skipUnless(os.getenv("FIND_PROJECTS_TEST_BROWSER"), "optional browser fixture")
    def test_mentioned_profile_is_not_publisher(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            for channel in [None,"msedge","chrome"]:
                try:
                    browser = pw.chromium.launch(channel=channel, headless=True)
                    break
                except Exception:
                    continue
            else:
                self.fail("browser fixture requested but no Chromium available")
            try:
                page = browser.new_page()
                page.set_content("""
                    <div data-e2e="detail-video-info"><h1>工具 <a href="https://www.douyin.com/user/other">@other</a></h1></div>
                    <div data-e2e="user-info"><a href="https://www.douyin.com/user/real"><img alt=""></a>
                    <a href="https://www.douyin.com/user/real">发布者</a><span>粉丝6238</span></div>
                    <div data-e2e="video-player-digg">7</div><div data-e2e="feed-comment-icon">1</div>
                    <div data-e2e="comment-item"><a href="https://www.douyin.com/user/reader">读者</a>
                    <span>作者回复过</span><div class="content">github.com/fixture/repo</div></div>""")
                snapshot=page.evaluate(SNAPSHOT)
                self.assertEqual((snapshot["author"],snapshot["followers"],snapshot["likes"]),("发布者","6238","7"))
                self.assertEqual(snapshot["profile"],"https://www.douyin.com/user/real")
                self.assertFalse(snapshot["comments"][0]["author"])
            finally:
                browser.close()
