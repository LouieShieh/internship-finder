import gzip
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from internship_finder import net


class Handler(BaseHTTPRequestHandler):
    """A small job site on this computer: every path behaves in one particular way."""
    hits = []

    def do_GET(self):
        Handler.hits.append(self.path)
        first = Handler.hits.count(self.path) == 1
        status, headers, body = {
            "/ok": (200, {}, b"hello"),
            "/gzip": (200, {}, gzip.compress(b"hello")),
            "/busy-once": (429 if first else 200, {"Retry-After": "0"}, b"hello"),
            "/busy-for-an-hour": (429, {"Retry-After": "3600"}, b""),
            "/challenge": (403, {"cf-mitigated": "challenge"}, b"Security check"),
            "/refused": (403, {}, b'{"errorCode":"S22"}'),
            "/short": (302, {"Location": "http://jobs.invalid/123"}, b""),
        }.get(self.path, (404, {}, b""))
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class RequestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.hits.clear()
        self.sleeps = []
        patch = mock.patch.object(net, "PACER", net.Pacer(gaps={}, default=0, sleep=self.sleeps.append))
        patch.start()
        self.addCleanup(patch.stop)

    def test_plain_and_gzip_bodies(self):
        self.assertEqual(net.fetch(self.base + "/ok"), "hello")
        self.assertEqual(net.fetch(self.base + "/gzip"), "hello")

    def test_error_codes_are_visible_and_not_retried(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            net.fetch(self.base + "/missing")
        self.assertEqual(caught.exception.code, 404)
        self.assertEqual(Handler.hits, ["/missing"])

    def test_error_pages_can_be_read(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            net.fetch(self.base + "/refused")
        self.assertEqual(caught.exception.text, '{"errorCode":"S22"}')

    def test_a_busy_site_is_asked_again_after_a_pause(self):
        self.assertEqual(net.fetch(self.base + "/busy-once"), "hello")
        self.assertEqual(len(Handler.hits), 2)
        self.assertTrue(self.sleeps)

    def test_a_long_retry_after_means_not_now(self):
        with self.assertRaises(urllib.error.HTTPError):
            net.fetch(self.base + "/busy-for-an-hour")
        self.assertEqual(len(Handler.hits), 1)

    def test_a_browser_check_is_not_retried_and_the_site_is_skipped_after_a_few(self):
        for _ in range(net.BLOCKS_BEFORE_SKIPPING + 3):
            with self.assertRaises(net.Blocked):
                net.fetch(self.base + "/challenge")
        self.assertEqual(len(Handler.hits), net.BLOCKS_BEFORE_SKIPPING)

    def test_a_dead_site_is_skipped_after_a_few_failures(self):
        with mock.patch.object(net, "_open", side_effect=urllib.error.URLError("no such host")) as opened:
            for _ in range(5):
                with self.assertRaises((urllib.error.URLError, net.NotAsked)):
                    net.request("https://dead.example/1", retries=0)
            self.assertEqual(opened.call_count, net.FAILURES_BEFORE_SKIPPING)
            net.PACER.come_back("dead.example", 0)
            with self.assertRaises(urllib.error.URLError):
                net.request("https://dead.example/1", retries=0)
        self.assertEqual(opened.call_count, net.FAILURES_BEFORE_SKIPPING + 1)

    def test_short_links_are_followed_without_visiting_the_target(self):
        self.assertEqual(net.final_url(self.base + "/short"), "http://jobs.invalid/123")
        self.assertEqual(net.final_url(self.base + "/missing"), self.base + "/missing")


class PacerTest(unittest.TestCase):
    def test_requests_to_one_site_are_spaced_out(self):
        now, sleeps = [100.0], []
        pacer = net.Pacer(gaps={"workday": 2}, default=0, clock=lambda: now[0], sleep=sleeps.append)
        for _ in range(3):
            pacer.wait("workday")
        pacer.wait("example.com")
        self.assertEqual(sleeps, [2, 4])

    def test_browser_checks_make_the_gap_longer_and_answers_shorten_it_again(self):
        pacer = net.Pacer(gaps={"workday": 2}, default=0)
        for _ in range(2):
            pacer.record("workday", blocked=True)
        self.assertEqual(pacer.gap("workday"), 4.5)
        for _ in range(20):
            pacer.record("workday", blocked=True)
        self.assertEqual(pacer.gap("workday"), net.LONGEST_GAP)
        for _ in range(20):
            pacer.record("workday")
        self.assertEqual(pacer.gap("workday"), 2)

    def test_a_refusing_site_is_left_alone_until_the_caller_comes_back(self):
        now, sleeps = [100.0], []
        pacer = net.Pacer(gaps={"workday": 2}, default=0, clock=lambda: now[0], sleep=sleeps.append)
        for _ in range(net.BLOCKS_BEFORE_SKIPPING):
            pacer.record("workday", blocked=True)
        with self.assertRaises(net.NotAsked):
            pacer.wait("workday")
        pacer.come_back("workday", 20)
        pacer.wait("workday")
        self.assertEqual(sleeps, [20])

    def test_company_subdomains_share_one_site(self):
        self.assertEqual(net.site_of("https://acme.wd1.myworkdayjobs.com/x"), "workday")
        self.assertEqual(net.site_of("https://beta.wd5.myworkdayjobs.com/x"), "workday")
        self.assertEqual(net.site_of("https://jobs.lever.co/x"), net.site_of("https://api.lever.co/x"))
        self.assertEqual(net.site_of("https://jobs.ashbyhq.com/x"), "jobs.ashbyhq.com")


class CertificateTest(unittest.TestCase):
    def test_a_ca_bundle_is_found(self):
        self.assertGreater(net._context().cert_store_stats()["x509_ca"], 0)


if __name__ == "__main__":
    unittest.main()
