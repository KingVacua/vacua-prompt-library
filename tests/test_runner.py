import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import propel
import runner


class FakeModel:
    def __init__(self):
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return 'draft ' + str(len(self.prompts))


def make_evaluator(*score_sets):
    queue = list(score_sets)

    def evaluator(text, rubric):
        return queue.pop(0) if len(queue) > 1 else queue[0]

    return evaluator


def good(n=3):
    return [propel.THRESHOLD] * n


def bad(n=3):
    return [propel.THRESHOLD - 2] * n


def test_stops_early_when_scores_pass():
    model = FakeModel()
    result = runner.run('MUS-03', {}, model, make_evaluator(good()))
    assert result['iterations'] == 1
    assert len(model.prompts) == 1
    assert result['text'] == 'draft 1'


def test_revises_until_scores_pass():
    model = FakeModel()
    result = runner.run('MUS-03', {}, model, make_evaluator(bad(), good()))
    assert result['iterations'] == 2
    assert 'REVISE' in model.prompts[1]
    assert 'draft 1' in model.prompts[1]
    assert result['text'] == 'draft 2'


def test_caps_at_max_iterations():
    model = FakeModel()
    result = runner.run('MUS-03', {}, model, make_evaluator(bad()))
    assert result['iterations'] == propel.MAX_ITERS
    assert len(model.prompts) == propel.MAX_ITERS


def test_without_evaluator_runs_once():
    model = FakeModel()
    result = runner.run('MUS-03', {}, model)
    assert result['iterations'] == 1
    assert result['scores'] == []


def test_writes_log_line(tmp_path):
    log = tmp_path / 'log.jsonl'
    runner.run('MUS-03', {}, FakeModel(), make_evaluator(good()), log_path=str(log))
    lines = log.read_text().strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry['id'] == 'MUS-03'
    assert entry['iterations'] == 1
