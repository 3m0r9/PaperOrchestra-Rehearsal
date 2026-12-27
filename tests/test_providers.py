import pytest

from rehearsal import providers


@pytest.mark.parametrize(
    "error, says",
    [
        ("400 API key not valid. Please pass a valid API key.", "not accepted"),
        ("401 invalid x-api-key", "not accepted"),
        ("429 RESOURCE_EXHAUSTED", "billing"),
        ("402 credit balance is too low", "credit"),
        ("404 NOT_FOUND model", "not available"),
        ("529 overloaded_error", "overloaded"),
        ("maximum context length is 8192 tokens", "too long"),
        ("HTTPConnectionPool(host='127.0.0.1', port=11434): connection refused", "Ollama"),
        ("[Errno 11001] getaddrinfo failed", "internet"),
    ],
)
def test_errors_say_what_to_do(error, says):
    assert says in providers.explain(error)


@pytest.mark.parametrize("url", ["https://api.openai.com/v1/", "http://127.0.0.1:11434/v1", "http://localhost:1234/v1"])
def test_safe_addresses(url):
    assert providers.check_url(url) == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/v1",
        "http://127.0.0.1.example.com/v1",
        "http://localhost@example.com",
        "file:///etc",
        "ftp://x",
    ],
)
def test_papers_never_travel_unencrypted(url):
    with pytest.raises(ValueError):
        providers.check_url(url)
