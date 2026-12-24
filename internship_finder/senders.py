"""How a question reaches Claude. claude.py decides which postings to ask about; a sender passes one request on."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

# Dollars per million tokens: input, writing to the prompt cache, reading from it, output.
# https://platform.claude.com/docs/en/about-claude/pricing (December 2026, prompts of up to 100,000 tokens)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),
    "claude-sonnet-5-6": (2.00, 2.50, 0.10, 10.00),
    "claude-opus-5-6": (4.00, 5.00, 0.20, 20.00),
}
REFUSED = {"refused": True}  # asking again would be refused again, so this is kept like an answer


class Unavailable(Exception):
    """Claude can't be reached at all; the message says why and what to do."""


class Reply(NamedTuple):
    answer: dict | None = None
    problem: str = ""            # what went wrong, if there is no answer
    cost: float | None = 0.0     # dollars; None if it can't be known
    final: bool = False          # every other request would fail in the same way


class API:
    """The Claude API, through the anthropic package. Every request is paid for."""

    NAME = "the Claude API"
    PAID = True
    WORKERS = 8
    POSTINGS = None  # as many as the cost limit allows
    SIGN_IN = ("sign in with `ant auth login` or set ANTHROPIC_API_KEY "
               "(https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)")

    def __init__(self, sdk, client):
        self.sdk, self.client = sdk, client

    @classmethod
    def connect(cls):
        """The package finds your sign-in or key by itself."""
        try:
            import anthropic
        except ImportError:
            raise Unavailable("the anthropic package is missing: pip install anthropic") from None
        try:
            client = anthropic.Anthropic(timeout=120)
        except (anthropic.AnthropicError, TypeError, ValueError) as error:
            raise Unavailable(f"{error}; {cls.SIGN_IN}") from error
        if not (client.api_key or client.auth_token or getattr(client, "credentials", None)):
            raise Unavailable(f"you are not signed in to the Claude API; {cls.SIGN_IN}")
        return cls(anthropic, client)

    def send(self, request):
        try:
            response = self.client.messages.create(**request)
        except self.sdk.APIConnectionError as error:
            return Reply(problem=str(error), cost=None)  # an answer may have been written and billed all the same
        except self.sdk.APIStatusError as error:
            # The SDK has already waited and tried again where that can help. Any other 4xx would meet every request.
            problem = f"HTTP {error.status_code}: {error.message}"
            if error.status_code == 401:
                problem += f"; {self.SIGN_IN}"
            return Reply(problem=problem,
                         final=error.status_code < 500 and error.status_code not in (408, 409, 429))
        except (self.sdk.AnthropicError, TypeError) as error:
            return Reply(problem=f"{error}; {self.SIGN_IN}", final=True)
        cost = self.price(request["model"], response.usage)
        if response.stop_reason == "refusal":
            return Reply(REFUSED, cost=cost)
        if response.stop_reason != "end_turn":
            return Reply(problem=f"the answer broke off ({response.stop_reason})", cost=cost)
        text = next((block.text for block in reversed(response.content) if block.type == "text"), "")
        try:
            answer = json.loads(text)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            return Reply(problem="the answer is not in the agreed form", cost=cost)
        return Reply(answer, cost=cost)

    @staticmethod
    def price(model, usage):
        plain, write, read, output = PRICES[model]
        return (usage.input_tokens * plain + (usage.cache_creation_input_tokens or 0) * write
                + (usage.cache_read_input_tokens or 0) * read + usage.output_tokens * output) / 1e6


class ClaudeCode:
    """The Claude Code command that is installed and signed in on this computer.

    With a claude.ai sign-in, requests count toward the limits of that plan (Pro, Max, ...), which are shared with
    everything else you do in Claude. So one run asks about fewer postings, and only a few at a time. This class only
    starts the command. It never sees the sign-in.
    """

    NAME = "Claude Code"
    PAID = False
    WORKERS = 4      # each one is a program of its own
    POSTINGS = 100   # in one run
    SECONDS = 180    # for one answer
    SIGN_IN = "sign in with `claude auth login`"
    # Messages that every other request would get as well: signed out, a used-up plan, an unknown model.
    FINAL = re.compile(r"log(ged)? ?in\b|authenticat|oauth|\blimit\b|credit|billing|\bmodel\b", re.I)
    KEEP = {"CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH"}

    def __init__(self, path, run=subprocess.run):
        self.path, self.run = path, run

    @classmethod
    def connect(cls, run=subprocess.run):
        usual = Path.home() / ".local/bin/claude"
        path = shutil.which("claude") or (str(usual) if usual.exists() else None)
        if not path:
            raise Unavailable("the claude command is missing: https://code.claude.com/docs/en/setup")
        sender = cls(path, run)
        try:
            status = json.loads(sender.start(["auth", "status"], 30).stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            problem = f"`claude auth status` gave no answer ({type(error).__name__}); try `claude update`"
            raise Unavailable(problem) from error
        if not (isinstance(status, dict) and status.get("loggedIn")):
            raise Unavailable(f"Claude Code is not signed in; {cls.SIGN_IN}")
        return sender

    def start(self, arguments, seconds, text=""):
        """Run the command in an empty folder, so that no project file nearby becomes part of the question."""
        with tempfile.TemporaryDirectory() as empty:
            return self.run([self.path, *arguments], input=text, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=seconds, cwd=empty, env=self.environment(os.environ))

    @classmethod
    def environment(cls, variables):
        """Without API keys, which would be used, and billed, instead of the plan. Without the settings of a Claude Code
        session either, in case this program was started from one."""
        return {name: value for name, value in variables.items()
                if name in cls.KEEP or not name.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDECODE"))}

    def send(self, request):
        """A posting is text from the internet, so Claude gets no tools, no settings and no other context: whatever the
        posting says, the only thing that can happen is an answer."""
        output = request["output_config"]
        arguments = ["-p", "--output-format", "json", "--model", request["model"], "--effort", output["effort"],
                     "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
                     "--system-prompt", request["system"][0]["text"],
                     "--json-schema", json.dumps(output["format"]["schema"])]
        try:
            done = self.start(arguments, self.SECONDS, request["messages"][0]["content"])
        except subprocess.TimeoutExpired:
            return Reply(problem=f"no answer after {self.SECONDS} seconds", cost=None)
        except OSError as error:
            return Reply(problem=str(error), final=True)
        try:
            result = json.loads(done.stdout)
        except ValueError:
            result = None
        if not isinstance(result, dict):
            problem = (done.stderr or done.stdout).strip()[-300:] or f"claude ended with code {done.returncode}"
            return Reply(problem=problem, final=bool(self.FINAL.search(problem)))
        cost = result.get("total_cost_usd") or 0.0  # what it would have cost on the API
        if result.get("stop_reason") == "refusal":
            return Reply(REFUSED, cost=cost)
        if result.get("is_error"):
            problem = str(result.get("result") or result.get("subtype") or "unknown error")
            status = result.get("api_error_status")
            refused = isinstance(status, int) and 400 <= status < 500 and status not in (408, 409)
            return Reply(problem=problem, cost=cost, final=refused or bool(self.FINAL.search(problem)))
        answer = result.get("structured_output")
        if not isinstance(answer, dict):
            return Reply(problem="the answer is not in the agreed form", cost=cost)
        return Reply(answer, cost=cost)


SENDERS = {"api": API, "claude-code": ClaudeCode}
