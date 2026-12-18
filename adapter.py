"""Model adapter: turns a provider API into the model_fn(prompt) -> text that runner.run expects."""
import json
import os
import re
import urllib.request

NL = chr(10)
MAX_REPLY_CHARS = 1_000_000
MAX_RESPONSE_BYTES = 1_048_576


class ModelError(ValueError):
    """Raised when a model request or reply is invalid."""


def _post(url, headers, payload, timeout=60):
    body = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ModelError('model reply is too large')
    try:
        return json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise ModelError('model reply is not valid JSON') from None


def _call_post(post, url, headers, payload):
    try:
        return post(url, headers, payload)
    except ModelError:
        raise
    except Exception as exc:
        raise ModelError('model transport failed: ' + type(exc).__name__) from None


def make_model_fn(provider=None, model=None, api_key=None, base_url=None, max_tokens=2048, post=None):
    provider = provider if provider is not None else os.environ.get('PROPEL_PROVIDER', 'anthropic')
    model = model if model is not None else os.environ.get('PROPEL_MODEL')
    api_key = api_key if api_key is not None else os.environ.get('PROPEL_API_KEY')
    base_url = base_url if base_url is not None else os.environ.get('PROPEL_BASE_URL')
    post = _post if post is None else post
    if not isinstance(provider, str) or not provider.strip():
        raise ValueError('provider must be a non-empty string')
    if model is None or (isinstance(model, str) and not model.strip()):
        raise ValueError('PROPEL_MODEL and PROPEL_API_KEY must be set')
    if not isinstance(model, str):
        raise ValueError('model must be a string')
    if api_key is None or (isinstance(api_key, str) and not api_key.strip()):
        raise ValueError('PROPEL_MODEL and PROPEL_API_KEY must be set')
    if not isinstance(api_key, str):
        raise ValueError('api_key must be a string')
    if base_url is not None and not isinstance(base_url, str):
        raise ValueError('base_url must be a string')
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
        raise ValueError('max_tokens must be a positive integer')
    if not callable(post):
        raise ValueError('post must be callable')
    if provider == 'anthropic':
        url = (base_url or 'https://api.anthropic.com') + '/v1/messages'
        headers = {
            'x-api-key': api_key,
            'anthropic-version': '2023-06-01',
            'content-type': 'application/json',
        }

        def model_fn(prompt):
            if not isinstance(prompt, str):
                raise ModelError('prompt must be a string')
            payload = {'model': model, 'max_tokens': max_tokens, 'messages': [{'role': 'user', 'content': prompt}]}
            data = _call_post(post, url, headers, payload)
            if not isinstance(data, dict):
                raise ModelError('model reply must be a map')
            content = data.get('content')
            if not isinstance(content, list):
                raise ModelError('model reply has invalid content')
            parts = []
            total = 0
            for block in content:
                if not isinstance(block, dict):
                    raise ModelError('model reply has invalid content')
                if block.get('type') == 'text':
                    text = block.get('text')
                    if not isinstance(text, str):
                        raise ModelError('model reply has invalid text')
                    total += len(text)
                    if total > MAX_REPLY_CHARS:
                        raise ModelError('model reply is too large')
                    parts.append(text)
            reply = ''.join(parts)
            if not reply.strip():
                raise ModelError('model reply is empty')
            return reply

    elif provider == 'openai':
        url = (base_url or 'https://api.openai.com/v1') + '/chat/completions'
        headers = {'Authorization': 'Bearer ' + api_key, 'content-type': 'application/json'}

        def model_fn(prompt):
            if not isinstance(prompt, str):
                raise ModelError('prompt must be a string')
            payload = {'model': model, 'messages': [{'role': 'user', 'content': prompt}]}
            data = _call_post(post, url, headers, payload)
            if not isinstance(data, dict):
                raise ModelError('model reply must be a map')
            choices = data.get('choices')
            if not isinstance(choices, list) or not choices:
                raise ModelError('model reply has invalid choices')
            first = choices[0]
            if not isinstance(first, dict):
                raise ModelError('model reply has invalid choices')
            message = first.get('message')
            if not isinstance(message, dict):
                raise ModelError('model reply has invalid message')
            reply = message.get('content')
            if not isinstance(reply, str):
                raise ModelError('model reply has invalid text')
            if len(reply) > MAX_REPLY_CHARS:
                raise ModelError('model reply is too large')
            if not reply.strip():
                raise ModelError('model reply is empty')
            return reply

    else:
        raise ValueError('unknown provider: ' + repr(provider))
    return model_fn


def make_evaluator_fn(model_fn):
    if not callable(model_fn):
        raise ValueError('model_fn must be callable')

    def evaluator_fn(text, rubric):
        if not isinstance(text, str):
            raise ValueError('text must be a string')
        if not isinstance(rubric, (list, tuple)) or not rubric:
            raise ValueError('rubric must be a non-empty list')
        for item in rubric:
            if not isinstance(item, str):
                raise ValueError('rubric items must be strings')
        criteria = NL.join(str(i + 1) + '. ' + r for i, r in enumerate(rubric))
        prompt = (
            'Score the draft from 1 to 5 on each criterion. '
            'Reply with only a JSON list of integers, one per criterion.'
            + NL + 'Criteria:' + NL + criteria + NL + 'Draft:' + NL + text
        )
        reply = model_fn(prompt)
        if not isinstance(reply, str):
            return [1] * len(rubric)
        match = re.search(r'\[[^\]]*\]', reply)
        try:
            scores = json.loads(match.group(0)) if match else []
        except ValueError:
            scores = []
        valid = (
            isinstance(scores, list)
            and len(scores) == len(rubric)
            and all(isinstance(s, int) and not isinstance(s, bool) and 1 <= s <= 5 for s in scores)
        )
        return scores if valid else [1] * len(rubric)

    return evaluator_fn
