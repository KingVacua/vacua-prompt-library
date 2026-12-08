"""Model adapter: turns a provider API into the model_fn(prompt) -> text that runner.run expects."""
import json
import os
import re
import urllib.request

NL = chr(10)


def _post(url, headers, payload, timeout=60):
    body = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def make_model_fn(provider=None, model=None, api_key=None, base_url=None, max_tokens=2048, post=_post):
    provider = provider or os.environ.get('PROPEL_PROVIDER', 'anthropic')
    model = model or os.environ.get('PROPEL_MODEL')
    api_key = api_key or os.environ.get('PROPEL_API_KEY')
    base_url = base_url or os.environ.get('PROPEL_BASE_URL')
    if not model or not api_key:
        raise ValueError('PROPEL_MODEL and PROPEL_API_KEY must be set')
    if provider == 'anthropic':
        url = (base_url or 'https://api.anthropic.com') + '/v1/messages'
        headers = {
            'x-api-key': api_key,
            'anthropic-version': '2023-06-01',
            'content-type': 'application/json',
        }

        def model_fn(prompt):
            payload = {'model': model, 'max_tokens': max_tokens, 'messages': [{'role': 'user', 'content': prompt}]}
            data = post(url, headers, payload)
            return ''.join(b.get('text', '') for b in data['content'] if b.get('type') == 'text')

    elif provider == 'openai':
        url = (base_url or 'https://api.openai.com/v1') + '/chat/completions'
        headers = {'Authorization': 'Bearer ' + api_key, 'content-type': 'application/json'}

        def model_fn(prompt):
            payload = {'model': model, 'messages': [{'role': 'user', 'content': prompt}]}
            data = post(url, headers, payload)
            return data['choices'][0]['message']['content']

    else:
        raise ValueError('unknown provider: ' + provider)
    return model_fn


def make_evaluator_fn(model_fn):
    def evaluator_fn(text, rubric):
        criteria = NL.join(str(i + 1) + '. ' + r for i, r in enumerate(rubric))
        prompt = (
            'Score the draft from 1 to 5 on each criterion. '
            'Reply with only a JSON list of integers, one per criterion.'
            + NL + 'Criteria:' + NL + criteria + NL + 'Draft:' + NL + text
        )
        reply = model_fn(prompt)
        match = re.search(r'\[[^\]]*\]', reply)
        try:
            scores = json.loads(match.group(0)) if match else []
        except ValueError:
            scores = []
        valid = len(scores) == len(rubric) and all(isinstance(s, int) and 1 <= s <= 5 for s in scores)
        return scores if valid else [1] * len(rubric)

    return evaluator_fn
