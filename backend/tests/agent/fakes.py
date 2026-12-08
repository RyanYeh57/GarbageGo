"""Offline stand-in for anthropic.Anthropic: replays scripted responses and records every request."""
from types import SimpleNamespace

import anthropic
import httpx2


class FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        r = self._responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def text(s):
    return SimpleNamespace(type="text", text=s)


def tool_use(id_, name, input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def thinking():
    return SimpleNamespace(type="thinking", thinking="", signature="sig")


def resp(blocks, stop_reason, request_id="req_test"):
    return SimpleNamespace(content=blocks, stop_reason=stop_reason, _request_id=request_id,
                           usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def connection_error():
    return anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.invalid/v1/messages"))
