"""Agent-mode runner: drives a compiled prompt through a model with self-revision and logging."""
import json
import os

import adapter
import propel

NL = chr(10)


def _call_model(model_fn, prompt):
    try:
        text = model_fn(prompt)
    except adapter.ModelError:
        raise
    except Exception as exc:
        raise ValueError('model call failed: ' + type(exc).__name__) from None
    if not isinstance(text, str):
        raise ValueError('model reply must be a string')
    if len(text) > adapter.MAX_REPLY_CHARS:
        raise ValueError('model reply is too large')
    if not text.strip():
        raise ValueError('model reply is empty')
    return text


def _call_evaluator(evaluator_fn, text, rubric):
    try:
        scores = evaluator_fn(text, rubric)
    except adapter.ModelError:
        raise
    except Exception as exc:
        raise ValueError('evaluator call failed: ' + type(exc).__name__) from None
    if not isinstance(scores, list) or len(scores) != len(rubric):
        raise ValueError('evaluator returned invalid scores')
    for score in scores:
        if isinstance(score, bool) or not isinstance(score, int) or not (1 <= score <= 5):
            raise ValueError('evaluator returned invalid scores')
    return scores


def run(pid, values, model_fn, evaluator_fn=None, log_path=None):
    if not callable(model_fn):
        raise ValueError('model_fn must be callable')
    if evaluator_fn is not None and not callable(evaluator_fn):
        raise ValueError('evaluator_fn must be callable')
    if log_path is not None:
        if not isinstance(log_path, (str, os.PathLike)) or str(log_path) == '':
            raise ValueError('log_path must be a non-empty path')
    prompt = propel.compile_prompt(pid, values)
    rubric = propel.LIB[pid]['rubric']
    text = _call_model(model_fn, prompt)
    scores = []
    iterations = 1
    if evaluator_fn:
        scores = _call_evaluator(evaluator_fn, text, rubric)
        while min(scores) < propel.THRESHOLD and iterations < propel.MAX_ITERS:
            revise = prompt + NL + 'REVISE. Previous draft:' + NL + text + NL + 'Scores: ' + str(scores)
            text = _call_model(model_fn, revise)
            iterations += 1
            scores = _call_evaluator(evaluator_fn, text, rubric)
    if log_path:
        entry = {
            'id': pid,
            'scores': scores,
            'iterations': iterations,
        }
        line = json.dumps(entry) + NL
        with open(log_path, 'a', encoding='utf-8') as handle:
            handle.write(line)
    return {'text': text, 'scores': scores, 'iterations': iterations}
