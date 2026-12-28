"""HTTP helpers (standard library only): certificates, retries, and pacing per site.

Python builds from python.org on macOS ship without CA certificates until "Install Certificates.command" is run.
_context() finds a bundle that is already on the computer (certifi, or the system's own file), so requests go
straight through instead of failing first. curl is only a last resort.

Two rules keep the tool a polite client. Each site gets requests no faster than its gap in GAPS, and when a site
answers with a browser check ("are you human?"), the request raises Blocked and the gap for that site grows. The
check is never worked around; after several in a row the site is left alone (NotAsked) until the caller decides to
come back later.
"""

import email.message
import gzip
import os
import shutil
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from . import __version__

USER_AGENT = f"internship-finder/{__version__}"
CA_FILES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")
RETRY_CODES = {429, 500, 502, 503, 504}
MAX_WAIT = 30  # seconds; a longer Retry-After is treated as "not now"

# Sites that share one front door are paced together, whatever the company's subdomain is.
SITE_GROUPS = (("myworkdayjobs.com", "workday"), ("myworkdaysite.com", "workday"), ("icims.com", "icims"),
               ("ultipro.com", "ukg"), ("ukg.net", "ukg"), ("oraclecloud.com", "oracle"), ("adp.com", "adp"),
               ("lever.co", "lever"), ("csod.com", "cornerstone"))
# Seconds between requests to one site. Lever and Cornerstone ask for theirs in robots.txt.
GAPS = {"workday": 2.0, "lever": 1.0, "cornerstone": 10.0}
DEFAULT_GAP = 0.12
# Each browser check makes the gap 1.5 times as long, up to this; answers bring it back down. Asked every 12 seconds,
# Workday answered 46 of 81 links in a quarter of an hour before it refused six in a row.
LONGEST_GAP = 12.0
BLOCKS_BEFORE_SKIPPING = 6
FAILURES_BEFORE_SKIPPING = 3  # no answer at all: timeouts, unknown host


class Blocked(Exception):
    """The site asked for a browser check."""


class NotAsked(Blocked):
    """The site has just refused or left unanswered several requests in a row, so this one was not sent."""


def _context():
    context = ssl.create_default_context()
    if context.cert_store_stats()["x509_ca"]:
        return context
    try:
        import certifi  # not required; used when it happens to be installed
        files = (certifi.where(), *CA_FILES)
    except ImportError:
        files = CA_FILES
    for path in files:
        if Path(path).exists():
            try:
                context.load_verify_locations(cafile=path)
                break
            except (ssl.SSLError, OSError):
                continue
    return context


_CONTEXT = _context()


def site_of(url):
    host = (urlsplit(url).hostname or "").lower()
    return next((name for suffix, name in SITE_GROUPS if host.endswith(suffix)), host)


class Pacer:
    """Spaces out requests to one site and remembers which sites refuse or don't answer in this run."""

    def __init__(self, gaps=None, default=DEFAULT_GAP, clock=time.monotonic, sleep=time.sleep):
        self.gaps = GAPS if gaps is None else gaps
        self.default, self.clock, self.sleep = default, clock, sleep
        self.lock = threading.Lock()
        self.next_time, self.blocks, self.failures = {}, {}, {}
        self.slower = {}  # site -> how many times longer than usual its gap is at the moment

    def gap(self, site):
        usual = self.gaps.get(site, self.default)
        return max(usual, min(usual * self.slower.get(site, 1), LONGEST_GAP))

    def wait(self, site):
        """Block until it is this request's turn, or raise if the site has failed several times in a row."""
        with self.lock:
            if self.blocks.get(site, 0) >= BLOCKS_BEFORE_SKIPPING:
                raise NotAsked(f"{site} keeps asking for a browser check")
            if self.failures.get(site, 0) >= FAILURES_BEFORE_SKIPPING:
                raise NotAsked(f"{site} isn't answering")
            now = self.clock()
            start = max(now, self.next_time.get(site, 0))
            self.next_time[site] = start + self.gap(site)
        if start > now:
            self.sleep(start - now)

    def slow_down(self, site, seconds):
        """The site said "too many requests": push everything queued for it back."""
        with self.lock:
            self.next_time[site] = max(self.next_time.get(site, 0), self.clock() + seconds)

    def record(self, site, blocked=False, failed=False):
        with self.lock:
            self.blocks[site] = self.blocks.get(site, 0) + 1 if blocked else 0
            slower = self.slower.get(site, 1)
            self.slower[site] = min(slower * 1.5, 8) if blocked else max(slower * 0.8, 1)
            self.failures[site] = self.failures.get(site, 0) + 1 if failed else 0

    def come_back(self, site, seconds):
        """Ask a site again that was being left alone, after a pause."""
        with self.lock:
            self.blocks[site] = self.failures[site] = 0
            self.next_time[site] = max(self.next_time.get(site, 0), self.clock() + seconds)


PACER = Pacer()


def _ssl_failure(error):
    return isinstance(error, urllib.error.URLError) and isinstance(error.reason, ssl.SSLError)


def _curl(args):
    """Run curl and return (status, final_url, body)."""
    if not shutil.which("curl"):
        raise RuntimeError("SSL certificate check failed and curl is not installed. "
                           "Install certificates for this Python (macOS: run 'Install Certificates.command').")
    marker = "%{stderr}%{http_code} %{url_effective}"
    done = subprocess.run(["curl", "-sL", "-A", USER_AGENT, "-w", marker, *args], capture_output=True, check=True)
    status, _, final = done.stderr.decode(errors="replace").strip().partition(" ")
    return int(status or 0), final, done.stdout


def _error_text(error):
    """The start of an error page (some sites say there what is wrong), closing the connection."""
    try:
        return error.read(2000).decode("utf-8", errors="replace")
    except (OSError, ValueError, AttributeError):
        return ""
    finally:
        error.close()


def _open(url, timeout, data=None, headers=None):
    """One request. Returns (final_url, body); raises HTTPError with the real status code."""
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_CONTEXT) as response:
            body = response.read()
            # Some sites send gzip even though we don't ask for it.
            return response.geturl(), gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
    except urllib.error.HTTPError as error:
        error.text = _error_text(error)
        if (error.headers or {}).get("cf-mitigated") == "challenge":
            raise Blocked(f"{urlsplit(url).hostname} asked for a browser check") from error
        raise
    except urllib.error.URLError as error:
        if not _ssl_failure(error) or data is not None:
            raise
    status, final, body = _curl(["--max-time", str(timeout), url])
    if status >= 400:
        raise urllib.error.HTTPError(final or url, status, "HTTP error", email.message.Message(), None)
    return final or url, body


def _retry_after(error):
    value = (error.headers or {}).get("Retry-After", "")
    return int(value) if str(value).isdigit() else None


def _timed_out(error):
    return isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError)


def request(url, timeout=60, retries=2, data=None, headers=None, retry_timeouts=True):
    """Fetch a URL politely: wait for the site's turn, retry when it is busy. Returns (final_url, body).

    timeout counts per server address, so a dead host with three addresses takes three times as long; callers that
    read hundreds of pages turn retry_timeouts off.
    """
    site = site_of(url)
    for attempt in range(retries + 1):
        PACER.wait(site)
        try:
            result = _open(url, timeout, data, headers)
        except Blocked:
            PACER.record(site, blocked=True)
            raise
        except urllib.error.HTTPError as error:
            PACER.record(site)
            pause = _retry_after(error) or 2 * 2 ** attempt
            if error.code not in RETRY_CODES or attempt == retries or pause > MAX_WAIT:
                raise
            PACER.slow_down(site, pause)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            PACER.record(site, failed=True)
            if attempt == retries or (_timed_out(error) and not retry_timeouts):
                raise
            PACER.slow_down(site, 1)
        else:
            PACER.record(site)
            return result
    raise AssertionError("unreachable")


def fetch_bytes(url, timeout=60, retries=2):
    """GET a URL and return the raw body. Raises on network errors, HTTP error codes and browser checks."""
    return request(url, timeout, retries)[1]


def fetch(url, timeout=60, retries=2):
    """GET a URL and return the body as text."""
    return fetch_bytes(url, timeout, retries).decode("utf-8", errors="replace")


class _StopAtRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # makes urllib raise HTTPError with the redirect's headers instead of following it


def final_url(url, timeout=10, hops=5):
    """Follow a short link (such as go.vansh.nyc/abc) until it leaves the shortener, and return that address.

    The destination itself is not requested, so this works even when that site is slow or down. Returns the input
    unchanged when the link can't be followed.
    """
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_CONTEXT), _StopAtRedirect)
    shortener, current = urlsplit(url).hostname, url
    for _ in range(hops):
        try:
            opener.open(urllib.request.Request(current, headers={"User-Agent": USER_AGENT}), timeout=timeout).close()
            return current
        except urllib.error.HTTPError as error:
            error.close()
            target = error.headers.get("Location") if 300 <= error.code < 400 else None
            if not target:
                return current
            current = urljoin(current, target)
            if urlsplit(current).hostname != shortener:
                return current
        except urllib.error.URLError as error:
            if not _ssl_failure(error):
                return current
            try:
                return _curl(["--max-time", str(timeout), "-o", os.devnull, current])[1] or current
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError):
                return current
        except (OSError, ValueError):
            return current
    return current
