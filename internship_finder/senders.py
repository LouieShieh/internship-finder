"""How a question reaches Claude. claude.py decides which postings to ask about; a sender passes one request on."""

import json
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

    WORKERS = 8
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
