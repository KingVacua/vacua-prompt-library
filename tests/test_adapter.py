import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import adapter


def fake_post_factory(reply):
    calls = []

    def post(url, headers, payload):
        calls.append((url, headers, payload))
        return reply

    return post, calls


def test_anthropic_request_and_parse():
    post, calls = fake_post_factory({'content': [{'type': 'text', 'text': 'hi '}, {'type': 'text', 'text': 'there'}]})
    fn = adapter.make_model_fn('anthropic', 'm1', 'key123', post=post)
    assert fn('hello') == 'hi there'
    url, headers, payload = calls[0]
    assert url == 'https://api.anthropic.com/v1/messages'
    assert headers['x-api-key'] == 'key123'
    assert headers['anthropic-version'] == '2023-06-01'
    assert payload['model'] == 'm1'
    assert payload['messages'] == [{'role': 'user', 'content': 'hello'}]


def test_openai_request_and_parse():
    post, calls = fake_post_factory({'choices': [{'message': {'content': 'ok'}}]})
    fn = adapter.make_model_fn('openai', 'm2', 'k', base_url='https://example.test/v1', post=post)
    assert fn('hello') == 'ok'
    url, headers, payload = calls[0]
    assert url == 'https://example.test/v1/chat/completions'
    assert headers['Authorization'] == 'Bearer k'


def test_missing_credentials_raise(monkeypatch):
    monkeypatch.delenv('PROPEL_API_KEY', raising=False)
    monkeypatch.delenv('PROPEL_MODEL', raising=False)
    with pytest.raises(ValueError):
        adapter.make_model_fn('anthropic')


def test_unknown_provider_raises():
    with pytest.raises(ValueError):
        adapter.make_model_fn('nope', 'm', 'k')


def test_evaluator_parses_scores():
    ev = adapter.make_evaluator_fn(lambda prompt: 'Scores: [4, 5, 3]')
    assert ev('draft', ['a', 'b', 'c']) == [4, 5, 3]


def test_evaluator_fails_closed_on_bad_reply():
    rubric = ['a', 'b', 'c']
    assert adapter.make_evaluator_fn(lambda p: 'no list here')('d', rubric) == [1, 1, 1]
    assert adapter.make_evaluator_fn(lambda p: '[4, 5]')('d', rubric) == [1, 1, 1]
    assert adapter.make_evaluator_fn(lambda p: '[4, 9, 3]')('d', rubric) == [1, 1, 1]
