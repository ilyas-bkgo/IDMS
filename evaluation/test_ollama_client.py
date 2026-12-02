"""The client translates malformed service responses into application errors."""

import io
import json

import pytest

import ollama_client


def mock_http(monkeypatch, handler):
    def urlopen(request, *, timeout):
        assert timeout == 180
        return io.BytesIO(json.dumps(handler(request)).encode())

    monkeypatch.setattr(ollama_client, "urlopen", urlopen)


@pytest.mark.parametrize("value", [None, [], {"embeddings": None}, {"embeddings": "x"},
                                   {"embeddings": [[]]}, {"embeddings": [[True]]},
                                   {"embeddings": [[float("nan")]]}])
def test_invalid_embedding_responses_raise_model_error(monkeypatch, value):
    mock_http(monkeypatch, lambda request: value)
    with pytest.raises(ollama_client.ModelError):
        ollama_client.embed(["passage"])


def test_ordered_embedding_batches_keep_url_and_payload(monkeypatch):
    monkeypatch.setenv("IDMS_OLLAMA_URL", "http://localhost:11434///")
    batches = []

    def respond(request):
        assert request.full_url == "http://localhost:11434/api/embed"
        payload = json.loads(request.data)
        assert payload["model"] == ollama_client.EMBED_MODEL
        assert payload["truncate"] is False
        batches.append(payload["input"])
        return {"embeddings": [[int(text)] for text in payload["input"]]}

    mock_http(monkeypatch, respond)
    assert ollama_client.embed(list(map(str, range(33)))) == [[i] for i in range(33)]
    assert [len(batch) for batch in batches] == [16, 16, 1]


def test_chat_handles_non_objects_and_preserves_retry_sources(monkeypatch):
    source = {"text": "Passage", "page": 2}
    mock_http(monkeypatch, lambda request: [])
    with pytest.raises(ollama_client.ModelError):
        ollama_client.answer("Question", [source])

    payloads = []

    def respond(request):
        assert request.full_url.endswith("/api/chat")
        payloads.append(json.loads(request.data))
        if len(payloads) == 1:
            return {"done_reason": "length"}
        return {"message": {"content": json.dumps({"answer": "Answer", "citations": [1, 1]})}}

    mock_http(monkeypatch, respond)
    assert ollama_client.answer("Question", [source]) == {"answer": "Answer", "sources": [source]}
    assert json.loads(payloads[0]["messages"][-1]["content"]) == {
        "question": "Question", "passages": [{"id": 1, "text": "Passage"}],
    }
    assert payloads[0]["messages"][-1] == payloads[1]["messages"][-1]
    assert payloads[0]["messages"][0] != payloads[1]["messages"][0]
