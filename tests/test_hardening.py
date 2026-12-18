import copy
import json
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import adapter
import propel
import runner
import run_prompt


VALID_ENTRY = {
    'project': 'Music',
    'title': 'Brand voice',
    'role': 'brand strategist',
    'task': 'Rewrite this blurb: {blurb}.',
    'output': 'Rewritten blurb',
    'rubric': ['Exact counts', 'Matches voice'],
}

HOSTILE = (
    "x; rm -rf / $(touch /tmp/pwned) `echo hi` \"double\" 'single'\n"
    "second line $HOME"
)


def write_catalog(path, data):
    path.write_text(json.dumps(data), encoding='utf-8')
    return path


def run_cli(script, args, cwd, env=None):
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


def test_catalog_missing_file(tmp_path):
    path = tmp_path / 'vacua_prompt_library.json'
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'vacua_prompt_library.json' in msg
    assert '\n' not in msg


@pytest.mark.parametrize('content', [b'', b'{bad', b'[]', b'"x"', b'null', b'1'])
def test_catalog_bad_shapes(tmp_path, content):
    path = tmp_path / 'vacua_prompt_library.json'
    path.write_bytes(content)
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'vacua_prompt_library.json' in msg
    assert '\n' not in msg


def test_catalog_oversized(tmp_path):
    path = tmp_path / 'vacua_prompt_library.json'
    path.write_bytes(b' ' * (propel.MAX_CATALOG_BYTES + 1))
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'vacua_prompt_library.json' in msg
    assert 'too large' in msg
    assert '\n' not in msg


def test_catalog_entry_not_map(tmp_path):
    path = write_catalog(tmp_path / 'vacua_prompt_library.json', {'MUS-01': []})
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'MUS-01' in msg
    assert 'vacua_prompt_library.json' in msg
    assert '\n' not in msg


def test_catalog_missing_field(tmp_path):
    entry = copy.deepcopy(VALID_ENTRY)
    del entry['title']
    path = write_catalog(tmp_path / 'vacua_prompt_library.json', {'MUS-01': entry})
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'MUS-01' in msg
    assert 'title' in msg
    assert '\n' not in msg


@pytest.mark.parametrize(
    'field,value',
    [
        ('title', 123),
        ('task', None),
        ('project', ['x']),
        ('output', ''),
        ('rubric', 'not a list'),
        ('rubric', []),
        ('rubric', [1]),
        ('rubric', ['']),
    ],
)
def test_catalog_wrong_field_types(tmp_path, field, value):
    entry = copy.deepcopy(VALID_ENTRY)
    entry[field] = value
    path = write_catalog(tmp_path / 'vacua_prompt_library.json', {'MUS-01': entry})
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'MUS-01' in msg
    assert field in msg
    assert '\n' not in msg


def test_catalog_duplicate_ids(tmp_path):
    entry = json.dumps(VALID_ENTRY)
    raw = '{"MUS-01": %s, "MUS-01": %s}' % (entry, entry)
    path = tmp_path / 'vacua_prompt_library.json'
    path.write_text(raw, encoding='utf-8')
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'MUS-01' in msg
    assert 'vacua_prompt_library.json' in msg
    assert '\n' not in msg


@pytest.mark.parametrize(
    'pid',
    [
        '',
        'a/b',
        '..',
        'a..b',
        '.',
        'bad\nid',
        'bad\x00id',
        'caf\u00e9',
        'a' * 129,
    ],
)
def test_catalog_invalid_ids(tmp_path, pid):
    path = write_catalog(
        tmp_path / 'vacua_prompt_library.json', {pid: copy.deepcopy(VALID_ENTRY)}
    )
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'vacua_prompt_library.json' in msg
    assert '\n' not in msg


def test_catalog_unknown_extra_field(tmp_path):
    entry = copy.deepcopy(VALID_ENTRY)
    entry['extra'] = 'not allowed'
    path = write_catalog(tmp_path / 'vacua_prompt_library.json', {'MUS-01': entry})
    with pytest.raises(ValueError) as excinfo:
        propel.load_library(path)
    msg = str(excinfo.value)
    assert 'MUS-01' in msg
    assert 'extra' in msg
    assert '\n' not in msg


def test_catalog_bad_file_is_left_byte_identical(tmp_path):
    path = tmp_path / 'vacua_prompt_library.json'
    bad = b'{"MUS-01": '
    path.write_bytes(bad)
    with pytest.raises(ValueError):
        propel.load_library(path)
    assert path.read_bytes() == bad


def test_propel_cli_bad_catalog_leaves_file_and_no_compiled(tmp_path):
    shutil.copy(ROOT / 'propel.py', tmp_path / 'propel.py')
    catalog = tmp_path / 'vacua_prompt_library.json'
    bad = b'{"MUS-01": '
    catalog.write_bytes(bad)
    proc = run_cli(tmp_path / 'propel.py', ['all'], tmp_path)
    assert proc.returncode == 1
    assert proc.stderr.startswith('Error: ')
    assert proc.stderr.count('\n') == 1
    assert 'Traceback' not in proc.stderr
    assert catalog.read_bytes() == bad
    assert not (tmp_path / 'compiled').exists()


def test_propel_cli_missing_catalog(tmp_path):
    shutil.copy(ROOT / 'propel.py', tmp_path / 'propel.py')
    proc = run_cli(tmp_path / 'propel.py', ['MUS-01'], tmp_path)
    assert proc.returncode == 1
    assert proc.stderr.startswith('Error: ')
    assert proc.stderr.count('\n') == 1
    assert 'Traceback' not in proc.stderr
    assert 'vacua_prompt_library.json' in proc.stderr


def test_compile_all_writes_only_compiled_and_bad_catalog_preserves_it(tmp_path):
    shutil.copy(ROOT / 'propel.py', tmp_path / 'propel.py')
    shutil.copy(ROOT / 'vacua_prompt_library.json', tmp_path / 'vacua_prompt_library.json')
    proc = run_cli(tmp_path / 'propel.py', ['all'], tmp_path)
    assert proc.returncode == 0
    compiled = tmp_path / 'compiled'
    assert compiled.is_dir()
    files = sorted(p.name for p in compiled.iterdir())
    assert 'MUS-01.md' in files
    assert 'chain_song_launch.md' in files
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        'compiled',
        'propel.py',
        'vacua_prompt_library.json',
    ]
    before = {p.name: p.read_bytes() for p in compiled.iterdir()}
    (tmp_path / 'vacua_prompt_library.json').write_bytes(b'not json')
    proc = run_cli(tmp_path / 'propel.py', ['all'], tmp_path)
    assert proc.returncode == 1
    assert proc.stderr.startswith('Error: ')
    assert proc.stderr.count('\n') == 1
    assert (tmp_path / 'vacua_prompt_library.json').read_bytes() == b'not json'
    after = {p.name: p.read_bytes() for p in compiled.iterdir()}
    assert after == before


def test_run_prompt_unknown_flag_no_model_call(monkeypatch, capsys):
    called = []
    monkeypatch.setattr(
        adapter,
        'make_model_fn',
        lambda *a, **k: called.append('model') or (lambda prompt: 'x'),
    )
    code = run_prompt.main(['MUS-03', '--bogus'])
    captured = capsys.readouterr()
    assert code == 1
    assert called == []
    assert captured.out == ''
    assert captured.err.startswith('Error: ')
    assert captured.err.count('\n') == 1
    assert 'usage' not in captured.err.lower()
    assert 'Traceback' not in captured.err


@pytest.mark.parametrize(
    'args',
    [
        ['MUS-03', '--set'],
        ['MUS-03', '--set', 'blurb'],
        ['MUS-03', '--set', 'blurb='],
        ['MUS-03', '--log'],
    ],
)
def test_run_prompt_missing_value_no_model_call(monkeypatch, capsys, args):
    called = []
    monkeypatch.setattr(
        adapter,
        'make_model_fn',
        lambda *a, **k: called.append('model') or (lambda prompt: 'x'),
    )
    code = run_prompt.main(args)
    captured = capsys.readouterr()
    assert code == 1
    assert called == []
    assert captured.out == ''
    assert captured.err.startswith('Error: ')
    assert captured.err.count('\n') == 1
    assert 'usage' not in captured.err.lower()
    assert 'Traceback' not in captured.err


@pytest.mark.parametrize('pid', ['NOPE', '../MUS-03', 'bad\nid'])
def test_run_prompt_unknown_or_invalid_prompt_id_no_model_call(monkeypatch, capsys, pid):
    called = []
    monkeypatch.setattr(
        adapter,
        'make_model_fn',
        lambda *a, **k: called.append('model') or (lambda prompt: 'x'),
    )
    code = run_prompt.main([pid])
    captured = capsys.readouterr()
    assert code == 1
    assert called == []
    assert captured.out == ''
    assert captured.err.startswith('Error: ')
    assert captured.err.count('\n') == 1
    assert 'usage' not in captured.err.lower()
    assert 'Traceback' not in captured.err


def test_run_prompt_help_prints_usage():
    proc = run_cli(ROOT / 'run_prompt.py', ['--help'], ROOT)
    assert proc.returncode == 0
    assert 'usage:' in proc.stdout.lower()
    assert proc.stderr == ''


def test_run_prompt_cli_unknown_flag_exits_one():
    proc = run_cli(ROOT / 'run_prompt.py', ['MUS-03', '--bogus'], ROOT)
    assert proc.returncode == 1
    assert proc.stderr.startswith('Error: ')
    assert proc.stderr.count('\n') == 1
    assert 'usage' not in proc.stderr.lower()
    assert 'Traceback' not in proc.stderr


def test_propel_cli_help_and_errors():
    proc = run_cli(ROOT / 'propel.py', ['--help'], ROOT)
    assert proc.returncode == 0
    assert 'usage:' in proc.stdout.lower()
    assert proc.stderr == ''
    for args in (['--bogus'], [], ['NOPE']):
        proc = run_cli(ROOT / 'propel.py', args, ROOT)
        assert proc.returncode == 1
        assert proc.stderr.startswith('Error: ')
        assert proc.stderr.count('\n') == 1
        assert 'usage' not in proc.stderr.lower()
        assert 'Traceback' not in proc.stderr


def test_hostile_value_is_literal_in_prompt():
    out = propel.compile_prompt('MUS-03', {'blurb': HOSTILE})
    assert HOSTILE in out
    assert 'Missing inputs: none' in out


def test_hostile_value_does_not_expand_placeholders():
    hostile = '{blurb} @ID@ @TASK@ {other}'
    out = propel.compile_prompt('MUS-03', {'blurb': hostile})
    assert hostile in out
    assert '@ID@' in out
    assert '@TASK@' in out
    assert 'Missing inputs: none' in out


def test_adapter_payload_keeps_hostile_prompt_as_one_string():
    calls = []

    def post(url, headers, payload):
        calls.append(payload)
        return {'content': [{'type': 'text', 'text': 'ok'}]}

    fn = adapter.make_model_fn('anthropic', 'm', 'k', post=post)
    assert fn(HOSTILE) == 'ok'
    assert calls[0]['messages'] == [{'role': 'user', 'content': HOSTILE}]


def test_run_prompt_passes_hostile_value_literal(monkeypatch, capsys, tmp_path):
    seen = []

    def fake_model(prompt):
        seen.append(prompt)
        return 'ok'

    monkeypatch.setattr(adapter, 'make_model_fn', lambda *a, **k: fake_model)
    log = tmp_path / 'log.jsonl'
    code = run_prompt.main(
        ['MUS-03', '--set', 'blurb=' + HOSTILE, '--no-eval', '--log', str(log)]
    )
    assert code == 0
    assert seen == [propel.compile_prompt('MUS-03', {'blurb': HOSTILE})]
    assert HOSTILE in seen[0]


@pytest.mark.parametrize(
    'kwargs',
    [
        {'max_tokens': '2048'},
        {'max_tokens': True},
        {'max_tokens': 0},
        {'provider': 1},
        {'model': 123},
        {'api_key': 123},
        {'base_url': 123},
        {'post': 123},
    ],
)
def test_adapter_rejects_bad_arguments(kwargs):
    base = {'provider': 'anthropic', 'model': 'm', 'api_key': 'k'}
    base.update(kwargs)
    with pytest.raises(ValueError) as excinfo:
        adapter.make_model_fn(**base)
    assert '\n' not in str(excinfo.value)


def test_compile_prompt_rejects_bad_values():
    with pytest.raises(ValueError):
        propel.compile_prompt('MUS-03', {'blurb': 123})
    with pytest.raises(ValueError):
        propel.compile_prompt('MUS-03', ['blurb'])
    with pytest.raises(ValueError):
        propel.compile_prompt('MUS-03', {'': 'x'})
    with pytest.raises(ValueError):
        propel.compile_prompt('MUS-03', {'blurb': None})


def test_compile_chain_rejects_unknown_name():
    with pytest.raises(ValueError) as excinfo:
        propel.compile_chain('NOPE')
    assert 'NOPE' in str(excinfo.value)
    assert '\n' not in str(excinfo.value)


def test_runner_rejects_bad_values_and_scores(tmp_path):
    log = tmp_path / 'log.jsonl'
    with pytest.raises(ValueError):
        runner.run('MUS-03', [], lambda prompt: 'ok', log_path=str(log))
    assert not log.exists()
    with pytest.raises(ValueError):
        runner.run('MUS-03', {}, lambda prompt: 'ok', lambda text, rubric: [1], log_path=str(log))
    assert not log.exists()
    with pytest.raises(ValueError):
        runner.run(
            'MUS-03',
            {},
            lambda prompt: 'ok',
            lambda text, rubric: [propel.THRESHOLD] * len(rubric),
            log_path=123,
        )
    assert not log.exists()


def test_source_has_no_shell_command_building():
    for name in ('adapter.py', 'propel.py', 'run_prompt.py', 'runner.py'):
        text = (ROOT / name).read_text(encoding='utf-8')
        assert 'shell=True' not in text
        assert 'subprocess' not in text
        assert 'os.system' not in text
        assert 'os.popen' not in text


@pytest.mark.parametrize('provider', ['anthropic', 'openai'])
def test_adapter_transport_error_hides_secret(provider):
    secret = 'sk-test-' + 'secret-value-123'

    def post(url, headers, payload):
        raise RuntimeError(
            'Authorization: Bearer ' + secret + '\nx-api-key: ' + secret
        )

    fn = adapter.make_model_fn(provider, 'm', secret, post=post)
    with pytest.raises(ValueError) as excinfo:
        fn('hello')
    msg = str(excinfo.value)
    assert msg.find(secret) == -1
    assert '\n' not in msg
    assert 'Authorization' not in msg


def test_run_prompt_error_hides_env_secret(monkeypatch, capsys, tmp_path):
    secret = 'sk-test-' + 'secret-value-456'

    def fake_post(url, headers, payload):
        raise RuntimeError(
            'Authorization: Bearer ' + secret + '\nx-api-key: ' + secret
        )

    monkeypatch.setattr(adapter, '_post', fake_post)
    monkeypatch.setenv('PROPEL_API_KEY', secret)
    monkeypatch.setenv('PROPEL_MODEL', 'm')
    monkeypatch.setenv('PROPEL_PROVIDER', 'anthropic')
    log = tmp_path / 'log.jsonl'
    code = run_prompt.main(['MUS-03', '--log', str(log)])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out.find(secret) == -1
    assert captured.err.find(secret) == -1
    assert captured.err.startswith('Error: ')
    assert captured.err.count('\n') == 1
    assert 'Traceback' not in captured.err
    assert not log.exists()


def test_log_has_no_secret(monkeypatch, tmp_path):
    secret = 'sk-test-' + 'secret-value-789'
    monkeypatch.setenv('PROPEL_API_KEY', secret)
    log = tmp_path / 'log.jsonl'
    runner.run('MUS-03', {}, lambda prompt: 'ok', log_path=str(log))
    assert log.read_text(encoding='utf-8').find(secret) == -1


def test_run_prompt_log_has_no_secret(monkeypatch, tmp_path):
    secret = 'sk-test-' + 'secret-value-000'
    monkeypatch.setenv('PROPEL_API_KEY', secret)
    monkeypatch.setattr(adapter, 'make_model_fn', lambda *a, **k: (lambda prompt: 'ok'))
    log = tmp_path / 'log.jsonl'
    code = run_prompt.main(['MUS-03', '--no-eval', '--log', str(log)])
    assert code == 0
    assert log.read_text(encoding='utf-8').find(secret) == -1


def test_evaluator_rejects_boolean_scores():
    ev = adapter.make_evaluator_fn(lambda prompt: '[true, 4, 5]')
    assert ev('draft', ['a', 'b', 'c']) == [1, 1, 1]


@pytest.mark.parametrize(
    'provider,reply',
    [
        ('anthropic', []),
        ('anthropic', None),
        ('anthropic', {'content': []}),
        ('anthropic', {'content': [{'type': 'text', 'text': ''}]}),
        ('anthropic', {'content': 'bad'}),
        ('anthropic', {'content': [{'type': 'text', 'text': 123}]}),
        (
            'anthropic',
            {'content': [{'type': 'text', 'text': 'x' * (adapter.MAX_REPLY_CHARS + 1)}]},
        ),
        ('openai', []),
        ('openai', {'choices': []}),
        ('openai', {'choices': [{'message': {'content': ''}}]}),
        (
            'openai',
            {'choices': [{'message': {'content': 'x' * (adapter.MAX_REPLY_CHARS + 1)}}]},
        ),
        ('openai', {'choices': [{'message': {'content': None}}]}),
    ],
)
def test_adapter_bad_replies_raise_plain_value_error(provider, reply):
    fn = adapter.make_model_fn(provider, 'm', 'k', post=lambda url, headers, payload: reply)
    with pytest.raises(ValueError) as excinfo:
        fn('hello')
    msg = str(excinfo.value)
    assert msg
    assert '\n' not in msg


@pytest.mark.parametrize('exc', [RuntimeError('boom'), TimeoutError('timed out')])
def test_adapter_transport_exceptions_raise_plain_value_error(exc):
    def post(url, headers, payload):
        raise exc

    fn = adapter.make_model_fn('anthropic', 'm', 'k', post=post)
    with pytest.raises(ValueError) as excinfo:
        fn('hello')
    assert '\n' not in str(excinfo.value)


def test_runner_failure_leaves_log_unchanged(tmp_path):
    log = tmp_path / 'log.jsonl'
    log.write_text('previous\n', encoding='utf-8')

    def bad_model(prompt):
        raise RuntimeError('boom')

    with pytest.raises(ValueError):
        runner.run('MUS-03', {}, bad_model, log_path=str(log))
    assert log.read_text(encoding='utf-8') == 'previous\n'


def test_runner_failure_does_not_create_log(tmp_path):
    log = tmp_path / 'log.jsonl'
    with pytest.raises(ValueError):
        runner.run('MUS-03', {}, lambda prompt: '', log_path=str(log))
    assert not log.exists()


@pytest.mark.parametrize(
    'reply', [None, 123, '', 'x' * (adapter.MAX_REPLY_CHARS + 1)]
)
def test_runner_bad_model_reply_no_log(tmp_path, reply):
    log = tmp_path / 'log.jsonl'
    with pytest.raises(ValueError):
        runner.run('MUS-03', {}, lambda prompt: reply, log_path=str(log))
    assert not log.exists()


def test_runner_evaluator_failure_no_log(tmp_path):
    log = tmp_path / 'log.jsonl'

    def bad_eval(text, rubric):
        raise RuntimeError('boom')

    with pytest.raises(ValueError):
        runner.run('MUS-03', {}, lambda prompt: 'ok', bad_eval, log_path=str(log))
    assert not log.exists()


def test_runner_output_and_log_are_deterministic(tmp_path):
    log1 = tmp_path / 'a.jsonl'
    log2 = tmp_path / 'b.jsonl'

    def model(prompt):
        return 'draft'

    def evaluator(text, rubric):
        return [propel.THRESHOLD] * len(rubric)

    r1 = runner.run('MUS-03', {'blurb': 'x'}, model, evaluator, log_path=str(log1))
    r2 = runner.run('MUS-03', {'blurb': 'x'}, model, evaluator, log_path=str(log2))
    assert r1 == r2
    assert log1.read_bytes() == log2.read_bytes()
    entry = json.loads(log1.read_text(encoding='utf-8').strip())
    assert 'ts' not in entry


def test_run_prompt_output_is_deterministic(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(adapter, 'make_model_fn', lambda *a, **k: (lambda prompt: 'same text'))
    log = tmp_path / 'log.jsonl'
    code1 = run_prompt.main(['MUS-03', '--no-eval', '--log', str(log)])
    out1 = capsys.readouterr()
    code2 = run_prompt.main(['MUS-03', '--no-eval', '--log', str(log)])
    out2 = capsys.readouterr()
    assert code1 == code2 == 0
    assert out1.out == out2.out
    assert out1.err == out2.err
    lines = log.read_text(encoding='utf-8').splitlines()
    assert len(lines) == 2
    assert lines[0] == lines[1]


def test_runner_writes_only_log_path(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    out_dir = tmp_path / 'out'
    out_dir.mkdir()
    log = out_dir / 'log.jsonl'
    runner.run('MUS-03', {}, lambda prompt: 'ok', log_path=str(log))
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob('*')) == [
        'out',
        'out/log.jsonl',
    ]


def test_run_prompt_writes_only_log_path(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(adapter, 'make_model_fn', lambda *a, **k: (lambda prompt: 'ok'))
    log = tmp_path / 'log.jsonl'
    code = run_prompt.main(['MUS-03', '--no-eval', '--log', str(log)])
    assert code == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ['log.jsonl']
