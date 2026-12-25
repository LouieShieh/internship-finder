"""Have Claude read postings and keep the answers. ai.py and brief.py decide what to ask and what to believe, senders.py
sends it.

This is the only part of the program that can cost money, so it is careful: every answer is kept on disk and never paid
for twice, and no request is sent that could take a run over its limit. When anything goes wrong the roles keep the
score they already have.
"""

import copy
import hashlib
import html
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import ai
from .senders import PRICES, SENDERS, Unavailable

EFFORTS = ("low", "medium", "high")
MAX_TOKENS = 6000          # room for thinking; an answer itself is a few hundred tokens
USUAL_TOKENS = 900         # what an answer usually takes, for the estimate before a run
CHARS_PER_TOKEN = 3.2      # English text, for the same estimate
MINUTES = 10               # stop after this long; the next run goes on from there
GIVE_UP_AFTER = 5          # failures in a row


class Reader:
    """Reads postings with one model for one student, within one budget. The task is the question to ask about each of
    them, by default the one in ai.py.

    Raises ValueError for a setting that makes no sense. If Claude can't be reached, `stopped` says why, and only
    answers from earlier runs are available.
    """

    def __init__(self, settings, connect=None, clock=time.monotonic, task=None):
        if settings.ai_model not in PRICES:
            raise ValueError(f"[ai] model: {settings.ai_model!r} is not one of {', '.join(PRICES)}")
        if settings.ai_effort not in EFFORTS:
            raise ValueError(f"[ai] effort: {settings.ai_effort!r} is not one of {', '.join(EFFORTS)}")
        if settings.ai_through not in SENDERS:
            raise ValueError(f"[ai] through: {settings.ai_through!r} is not one of {', '.join(SENDERS)}")
        if (settings.ai_max_postings or 0) < 0:
            raise ValueError("[ai] max_postings can't be negative")
        sender = SENDERS[settings.ai_through]
        self.model, self.effort = settings.ai_model, settings.ai_effort
        self.paid, self.name = sender.PAID, sender.NAME
        self.limit = float(settings.ai_max_cost) if self.paid else math.inf
        self.most_postings = sender.POSTINGS if settings.ai_max_postings is None else settings.ai_max_postings
        self.task = task or ai.task(settings)
        self.folder = Path(settings.cache_dir) / "ai"
        self.clock, self.deadline = clock, 0
        self.lock = threading.Lock()
        self.sender = None
        self.stopped = ""        # why no more requests are sent
        self.start()
        try:
            self.sender = (connect or sender.connect)()
        except Unavailable as error:
            self.stopped = str(error)

    def start(self):
        self.cost = 0.0          # dollars, from the token counts that come back with the answers
        self.reserved = 0.0      # the most that the requests under way can still cost
        self.asked = self.kept = self.failed = self.declined = self.left = 0
        self.in_a_row = 0
        self.late = False        # it stopped only because the time was up

    def then(self, task):
        """A reader for another question, through the same connection and with what is left of the budget."""
        other = copy.copy(self)
        other.task, other.limit = task, self.limit - self.cost
        if self.late:
            other.stopped = ""
        other.start()
        return other

    # One posting ------------------------------------------------------------------------------------------------

    def request(self, role, text):
        """Everything that decides the answer. It is also the key under which the answer is kept."""
        return {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            # The instructions are the same for every posting, so from the second request on they are read from the
            # prompt cache at a tenth of the price.
            "system": [{"type": "text", "text": self.task.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": ai.question(role, text)}],
            "output_config": {"effort": self.effort, "format": {"type": "json_schema", "schema": self.task.answer}},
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
        chars = len(self.task.system) + len(request["messages"][0]["content"]) + len(json.dumps(self.task.answer))
        return (chars / 2 * write + MAX_TOKENS * output) / 1e6

    def ask(self, request):
        """Send one request. Returns the answer as a dict, or None: not sent, failed or unusable."""
        most = self.most(request)
        with self.lock:
            if not self.stopped and self.cost + self.reserved + most > self.limit:
                self.stopped = f"the limit of ${self.limit:.2f} per run is reached"
            if not self.stopped and self.clock() > self.deadline:
                self.stopped, self.late = f"{MINUTES} minutes are over", True
            if self.stopped:
                self.left += 1
                return None
            self.reserved += most
        reply = self.sender.send(request)
        with self.lock:
            self.reserved -= most
            self.cost += most if reply.cost is None else reply.cost
            if reply.answer is not None:
                self.asked += 1
                self.in_a_row = 0
                return reply.answer
            self.failed += 1
            self.in_a_row += 1
            if not self.stopped and (reply.final or self.in_a_row >= GIVE_UP_AFTER):
                self.stopped = " ".join(reply.problem.split())[:300]
        return None

    # All postings -----------------------------------------------------------------------------------------------

    def read(self, jobs, tell=lambda message: None):
        """Read [(role, posting)], the most promising first. Returns {url: what the task makes of the answer}."""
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
        if self.most_postings is not None:
            self.left += len(new[self.most_postings:])
            new = new[:self.most_postings]
        if new and not self.stopped:
            tell(f"asking {self.model} about {len(new)} postings: roughly ${self.estimate(new):.2f}, "
                 f"never more than ${self.limit:.2f}..." if self.paid else
                 f"asking {self.model} about {len(new)} postings through {self.name}, at most {MINUTES} minutes...")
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
        with ThreadPoolExecutor(max_workers=self.sender.WORKERS if self.sender else 1) as pool:
            for result in pool.map(one, waiting):
                results.append(result)
                if len(results) % (100 if self.paid else 20) == 0 and not self.stopped:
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
            readings[role.url] = self.task.parse(answer, role, text)
        except ValueError:
            self.failed += 1  # not in the agreed form: the role keeps its score

    def estimate(self, new):
        """What the new postings will cost, roughly."""
        plain, _, read, output = PRICES[self.model]
        shared = len(self.task.system) / CHARS_PER_TOKEN
        own = sum(len(request["messages"][0]["content"]) for _, _, request in new) / CHARS_PER_TOKEN
        return (own * plain + len(new) * (shared * read + USUAL_TOKENS * output)) / 1e6

    def summary(self):
        """One line for the end of a run."""
        new = f"for ${self.cost:.2f}" if self.paid else f"through {self.name}"
        parts = [f"{self.asked} new {new}", f"{self.kept} from earlier runs"]
        if self.failed:
            parts.append(f"{self.failed} failed")
        if self.declined:
            parts.append(f"{self.declined} declined by the model")
        if self.left:
            parts.append(f"{self.left} left for the next run")
        return ", ".join(parts)
