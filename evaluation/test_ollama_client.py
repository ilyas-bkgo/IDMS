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
        citations = [{"id": 1, "quote": "Passage"}] * 2
        return {"message": {"content": json.dumps({"answer": "Answer", "citations": citations})}}

    mock_http(monkeypatch, respond)
    assert ollama_client.answer("Question", [source]) == {
        "answer": "Answer", "sources": [source | {"quote": "Passage"}],
    }
    assert json.loads(payloads[0]["messages"][-1]["content"]) == {
        "question": "Question", "passages": [{"id": 1, "text": "Passage"}],
    }
    assert payloads[0]["messages"][-1] == payloads[1]["messages"][-1]
    assert payloads[0]["messages"][0] != payloads[1]["messages"][0]
    assert payloads[1]["think"] is False



def test_arabic_questions_get_explicit_language_and_duration_guidance(monkeypatch):
    def respond(request):
        payload = json.loads(request.data)
        assert "العربية الفصحى" in payload["messages"][0]["content"]
        assert "أيام تقويمية" in payload["messages"][0]["content"]
        assert "أيام عمل" in payload["messages"][0]["content"]
        assert payload["think"] is False
        response = {
            "answer": "٣٧ يومًا تقويميًا",
            "citations": [{"id": 1, "quote": "37 jours calendaires"}],
        }
        return {"message": {"content": json.dumps(response)}}

    mock_http(monkeypatch, respond)
    source = {"text": "Le préavis est de 37 jours calendaires.", "page": 2}
    result = ollama_client.answer("ما مدة الإشعار المسبق اللازمة لإنهاء العقد؟", [source])
    assert result == {
        "answer": "٣٧ يومًا تقويميًا", "sources": [source | {"quote": "37 jours calendaires"}],
    }


def test_arabic_answer_uses_verified_source_text(monkeypatch):
    source = {"text": "علم المملكة أحمر. شعار المملكة: الله، الوطن، الملك.", "page": 1}
    quote = "الله، الوطن، الملك."
    response = {"answer": "العلم أحمر.", "citations": [{"id": 1, "quote": quote}]}
    mock_http(monkeypatch, lambda request: {"message": {"content": json.dumps(response)}})
    assert ollama_client.answer("ما شعار المملكة؟", [source]) == {
        "answer": quote, "sources": [source | {"quote": quote}],
    }


def test_answer_abstains_when_quote_is_not_in_cited_passage(monkeypatch):
    sources = [{"text": "Le drapeau est rouge."}, {"text": "La devise est Dieu, la Patrie, le Roi."}]
    response = {"answer": "Dieu, la Patrie, le Roi.", "citations": [{"id": 1, "quote": "Dieu, la Patrie, le Roi."}]}
    mock_http(monkeypatch, lambda request: {"message": {"content": json.dumps(response)}})
    assert ollama_client.answer("Quelle est la devise ?", sources) == {"answer": None, "sources": []}


def test_retry_limits_context_and_rejects_citation_to_omitted_passage(monkeypatch):
    sources = [{"text": f"Article {number}", "page": number} for number in range(1, 5)]
    payloads = []

    def respond(request):
        payloads.append(json.loads(request.data))
        if len(payloads) == 1:
            return {"done_reason": "length"}
        response = {"answer": "Article 4", "citations": [{"id": 4, "quote": "Article 4"}]}
        return {"message": {"content": json.dumps(response)}}

    mock_http(monkeypatch, respond)
    with pytest.raises(ollama_client.ModelError, match="invalid source data"):
        ollama_client.answer("Question", sources)
    evidence = json.loads(payloads[1]["messages"][-1]["content"])["passages"]
    assert [entry["id"] for entry in evidence] == [1, 2, 3]
