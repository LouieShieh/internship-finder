"""Send postings to the Claude API and keep the answers. ai.py decides what to ask and what to believe.

This is the only part of the program that needs a package (`pip install anthropic`) and that costs money, so it is
careful with both: the package is imported only when the AI reading is on, every answer is kept on disk and never paid
for twice, and no request is sent that could take a run over its limit. When anything goes wrong the roles keep the
score they already have.
"""

import hashlib
import html
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import ai

# Dollars per million tokens: input, writing to the prompt cache, reading from it, output.
# https://platform.claude.com/docs/en/about-claude/pricing (December 2026, prompts of up to 100,000 tokens)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
    "claude-sonnet-5-6": (2.00, 2.50, 0.10, 10.00),
    "claude-opus-5-6": (4.00, 5.00, 0.20, 20.00),
}
EFFORTS = ("low", "medium", "high")
MAX_TOKENS = 6000          # room for thinking; an answer itself is a few hundred tokens
USUAL_TOKENS = 900         # what an answer usually takes, for the estimate before a run
CHARS_PER_TOKEN = 3.2      # English text, for the same estimate
WORKERS = 8
MINUTES = 10               # stop after this long; the next run goes on from there
GIVE_UP_AFTER = 5          # failures in a row
SIGN_IN = ("sign in with `ant auth login` or set ANTHROPIC_API_KEY "
           "(https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)")


class Unavailable(Exception):
    """The API can't be used at all; the message says why and what to do."""


def connect():
    """Return (the anthropic package, a client). The package finds your sign-in or key by itself."""
    try:
        import anthropic
    except ImportError:
        raise Unavailable("the anthropic package is missing: pip install anthropic") from None
    try:
        client = anthropic.Anthropic(timeout=120)
    except (anthropic.AnthropicError, TypeError, ValueError) as error:
        raise Unavailable(f"{error}; {SIGN_IN}") from error
    if not (client.api_key or client.auth_token or getattr(client, "credentials", None)):
        raise Unavailable(f"you are not signed in to the Claude API; {SIGN_IN}")
    return anthropic, client


class Reader:
    """Reads postings with one model for one student, within one budget.

    Raises ValueError for a setting that makes no sense. If the API can't be used, `stopped` says why, and only
    answers from earlier runs are available.
    """

    def __init__(self, settings, connect=connect, clock=time.monotonic):
        if settings.ai_model not in PRICES:
            raise ValueError(f"[ai] model: {settings.ai_model!r} is not one of {', '.join(PRICES)}")
        if settings.ai_effort not in EFFORTS:
            raise ValueError(f"[ai] effort: {settings.ai_effort!r} is not one of {', '.join(EFFORTS)}")
        self.model, self.effort, self.limit = settings.ai_model, settings.ai_effort, float(settings.ai_max_cost)
        self.system = ai.instructions(ai.describe_student(settings))
        self.folder = Path(settings.cache_dir) / "ai"
        self.clock, self.deadline = clock, 0
        self.lock = threading.Lock()
        self.cost = 0.0          # dollars, from the token counts the API reports
        self.reserved = 0.0      # the most that the requests under way can still cost
        self.asked = self.kept = self.failed = self.declined = self.left = 0
        self.in_a_row = 0
        self.sdk = self.client = None
        self.stopped = ""        # why no more requests are sent
        try:
            self.sdk, self.client = connect()
        except Unavailable as error:
            self.stopped = str(error)

    # One posting ------------------------------------------------------------------------------------------------

    def request(self, role, text):
        """Everything that decides the answer. It is also the key under which the answer is kept."""
        return {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            # The instructions are the same for every posting, so from the second request on they are read from the
            # prompt cache at a tenth of the price.
            "system": [{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": ai.question(role, text)}],
            "output_config": {"effort": self.effort, "format": {"type": "json_schema", "schema": ai.ANSWER}},
        }

    def path(self, request):
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()[:32]
        return self.folder / f"{key}.json"

    def remembered(self, request):
        """The answer to this exact request from an earlier run: a dict, or None."""
        try:
            return json.loads(self.path(request).read_text(encoding="utf-8"))["answer"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def remember(self, request, answer):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.path(request)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps({"model": self.model, "answer": answer}, ensure_ascii=False), encoding="utf-8")
        partial.replace(path)

    def most(self, request):
        """The most this request can cost: every character counted generously, and an answer of full length."""
        _, write, _, output = PRICES[self.model]
        chars = len(self.system) + len(request["messages"][0]["content"]) + len(json.dumps(ai.ANSWER))
        return (chars / 2 * write + MAX_TOKENS * output) / 1e6

    def price(self, usage):
        plain, write, read, output = PRICES[self.model]
        return (usage.input_tokens * plain + (usage.cache_creation_input_tokens or 0) * write
                + (usage.cache_read_input_tokens or 0) * read + usage.output_tokens * output) / 1e6

    def ask(self, request):
        """Send one request. Returns the answer as a dict, or None: not sent, failed or unusable."""
        most = self.most(request)
        with self.lock:
            if not self.stopped and self.cost + self.reserved + most > self.limit:
                self.stopped = f"the limit of ${self.limit:.2f} per run is reached"
            if not self.stopped and self.clock() > self.deadline:
                self.stopped = f"{MINUTES} minutes are over"
            if self.stopped:
                self.left += 1
                return None
            self.reserved += most
        cost, answer, problem, final = 0.0, None, "", False
        try:
            response = self.client.messages.create(**request)
            cost = self.price(response.usage)
            answer, problem = self.unpack(response)
        except self.sdk.APIConnectionError as error:
            cost, problem = most, str(error)  # nothing came back, but an answer may have been written and billed
        except self.sdk.APIStatusError as error:
            # The SDK has already waited and tried again where that can help. Any other 4xx would meet every request.
            problem = f"HTTP {error.status_code}: {error.message}"
            final = error.status_code < 500 and error.status_code not in (408, 409, 429)
            if error.status_code == 401:
                problem += f"; {SIGN_IN}"
        except (self.sdk.AnthropicError, TypeError) as error:
            problem, final = f"{error}; {SIGN_IN}", True
        with self.lock:
            self.reserved -= most
            self.cost += cost
            if answer is not None:
                self.asked += 1
                self.in_a_row = 0
                return answer
            self.failed += 1
            self.in_a_row += 1
            if not self.stopped and (final or self.in_a_row >= GIVE_UP_AFTER):
                self.stopped = " ".join(problem.split())[:300]
        return None

    @staticmethod
    def unpack(response):
        """(answer, "") or (None, what is wrong with the response)."""
        if response.stop_reason == "refusal":
            return {"refused": True}, ""  # asking again would be refused again, so this is kept like an answer
        if response.stop_reason != "end_turn":
            return None, f"the answer broke off ({response.stop_reason})"
        text = next((block.text for block in reversed(response.content) if block.type == "text"), "")
        try:
            answer = json.loads(text)
        except ValueError:
            answer = None
        return (answer, "") if isinstance(answer, dict) else (None, "the answer is not in the agreed form")

    # All postings -----------------------------------------------------------------------------------------------

    def read(self, jobs, tell=lambda message: None):
        """Read [(role, posting)], the most promising first. Returns {url: ai.Reading}."""
        readings, new = {}, []
        for role, posting in jobs:
            text = html.unescape(posting.text)
            request = self.request(role, text)
            answer = self.remembered(request)
            if answer is None:
                new.append((role, text, request))
            else:
                self.kept += 1
                self.keep(readings, role, text, answer)
        if new and not self.stopped:
            tell(f"asking {self.model} about {len(new)} postings: roughly ${self.estimate(new):.2f}, "
                 f"never more than ${self.limit:.2f}...")
        self.deadline = self.clock() + 60 * MINUTES

        def one(job):
            role, text, request = job
            answer = self.ask(request)
            if answer is not None:
                self.remember(request, answer)
            return role, text, answer

        # One at a time until the first answer: it fills the prompt cache for the others.
        waiting, results = iter(new), []
        for job in waiting:
            results.append(one(job))
            if self.asked or self.stopped:
                break
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for result in pool.map(one, waiting):
                results.append(result)
                if len(results) % 100 == 0 and not self.stopped:
                    tell(f"  {len(results)}/{len(new)}")
        for role, text, answer in results:
            if answer is not None:
                self.keep(readings, role, text, answer)
        return readings

    def keep(self, readings, role, text, answer):
        if answer.get("refused"):
            self.declined += 1
            return
        try:
            readings[role.url] = ai.judge(answer, role, text)
        except ValueError:
            self.failed += 1  # not in the agreed form: the role keeps its score

    def estimate(self, new):
        """What the new postings will cost, roughly."""
        plain, _, read, output = PRICES[self.model]
        shared = len(self.system) / CHARS_PER_TOKEN
        own = sum(len(request["messages"][0]["content"]) for _, _, request in new) / CHARS_PER_TOKEN
        return (own * plain + len(new) * (shared * read + USUAL_TOKENS * output)) / 1e6

    def summary(self):
        """One line for the end of a run."""
        parts = [f"{self.asked} new for ${self.cost:.2f}", f"{self.kept} from earlier runs"]
        if self.failed:
            parts.append(f"{self.failed} failed")
        if self.declined:
            parts.append(f"{self.declined} declined by the model")
        if self.left:
            parts.append(f"{self.left} left for the next run")
        return ", ".join(parts)
