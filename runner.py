"""Agent-mode runner: drives a compiled prompt through a model with self-revision and logging."""
import datetime
import json

import propel

NL = chr(10)


def run(pid, values, model_fn, evaluator_fn=None, log_path=None):
    prompt = propel.compile_prompt(pid, values)
    rubric = propel.LIB[pid]['rubric']
    text = model_fn(prompt)
    scores = []
    iterations = 1
    if evaluator_fn:
        scores = evaluator_fn(text, rubric)
        while min(scores) < propel.THRESHOLD and iterations < propel.MAX_ITERS:
            revise = prompt + NL + 'REVISE. Previous draft:' + NL + text + NL + 'Scores: ' + str(scores)
            text = model_fn(revise)
            iterations += 1
            scores = evaluator_fn(text, rubric)
    if log_path:
        entry = {
            'ts': datetime.datetime.now().isoformat(),
            'id': pid,
            'scores': scores,
            'iterations': iterations,
        }
        with open(log_path, 'a') as f:
            f.write(json.dumps(entry) + NL)
    return {'text': text, 'scores': scores, 'iterations': iterations}
