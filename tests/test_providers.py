"""Request formats and limit handling of each provider, with HTTP mocked out."""

import httpx
import pytest

from deskvoice.llm import Message, ProviderError, RateLimited
from deskvoice.llm.gemini import GeminiLLM
from deskvoice.llm.ollama import OllamaLLM
from deskvoice.llm.openai_compat import OpenAICompatLLM

MSGS = [Message("system", "be brief"), Message("user", "hi", images=["AAAA"])]


class Recorder:
    def __init__(self, status=200, body=None, headers=None, error=None):
        self.status, self.body, self.headers, self.error = status, body or {}, headers or {}, error
        self.calls = []

    def __call__(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers or {}})
        if self.error:
            raise self.error
        return httpx.Response(self.status, json=self.body, headers=self.headers,
                              request=httpx.Request("POST", url))


def test_ollama_request_and_reply(monkeypatch):
    rec = Recorder(body={"message": {"content": '{"action":"wait"}'}})
    monkeypatch.setattr(httpx, "post", rec)
    llm = OllamaLLM("local", "qwen2.5vl:7b", vision=True)
    assert llm.chat(MSGS, json_mode=True) == '{"action":"wait"}'
    sent = rec.calls[0]
    assert sent["url"] == "http://localhost:11434/api/chat"
    assert sent["json"]["format"] == "json" and sent["json"]["stream"] is False
    assert sent["json"]["messages"][1]["images"] == ["AAAA"]


def test_ollama_text_model_gets_no_images(monkeypatch):
    rec = Recorder(body={"message": {"content": "ok"}})
    monkeypatch.setattr(httpx, "post", rec)
    OllamaLLM("local", "qwen2.5:7b").chat(MSGS)
    assert "images" not in rec.calls[0]["json"]["messages"][1]


def test_ollama_not_running_is_a_provider_error(monkeypatch):
    monkeypatch.setattr(httpx, "post", Recorder(error=httpx.ConnectError("refused")))
    with pytest.raises(ProviderError, match="cannot reach Ollama"):
        OllamaLLM("local", "m").chat(MSGS)


def test_openai_compat_request_reply_and_rate_limit(monkeypatch):
    rec = Recorder(body={"choices": [{"message": {"content": "hello"}}]})
    monkeypatch.setattr(httpx, "post", rec)
    llm = OpenAICompatLLM("groq", "model-x", "https://api.groq.com/openai/v1/", "KEY", vision=True)
    assert llm.chat(MSGS, json_mode=True) == "hello"
    sent = rec.calls[0]
    assert sent["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer KEY"
    assert sent["json"]["response_format"] == {"type": "json_object"}
    parts = sent["json"]["messages"][1]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,AAAA")

    monkeypatch.setattr(httpx, "post", Recorder(429, {"error": "slow down"},
                                                headers={"retry-after": "12"}))
    with pytest.raises(RateLimited) as e:
        llm.chat(MSGS)
    assert e.value.retry_after == 12


def test_gemini_request_and_reply(monkeypatch):
    rec = Recorder(body={"candidates": [{"content": {"parts": [{"text": "hi "}, {"text": "there"}]}}]})
    monkeypatch.setattr(httpx, "post", rec)
    llm = GeminiLLM("gemini", "some-model", "KEY")
    assert llm.chat(MSGS + [Message("assistant", "prev")], json_mode=True) == "hi there"
    sent = rec.calls[0]
    assert sent["url"].endswith("/models/some-model:generateContent")
    assert sent["headers"]["x-goog-api-key"] == "KEY"
    body = sent["json"]
    assert body["systemInstruction"]["parts"][0]["text"] == "be brief"
    assert body["contents"][0]["parts"][1]["inline_data"]["data"] == "AAAA"
    assert body["contents"][1]["role"] == "model"
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_gemini_blocked_reply_and_limit(monkeypatch):
    monkeypatch.setattr(httpx, "post", Recorder(body={"promptFeedback": {"blockReason": "X"}}))
    with pytest.raises(ProviderError, match="empty or blocked"):
        GeminiLLM("g", "m", "K").chat(MSGS)
    monkeypatch.setattr(httpx, "post", Recorder(429))
    with pytest.raises(RateLimited):
        GeminiLLM("g", "m", "K").chat(MSGS)
