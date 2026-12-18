#!/usr/bin/env python3
"""Propel: compiles library templates into self-propelled prompts."""
import json
import os
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).parent
CATALOG_NAME = 'vacua_prompt_library.json'
MAX_CATALOG_BYTES = 1_048_576
THRESHOLD, MAX_ITERS = 4, 3
NL = chr(10)
REQUIRED_FIELDS = ('project', 'title', 'role', 'task', 'output', 'rubric')
USAGE = 'usage: propel.py all | <ID> | <chain>'
CHAINS = {
    'song_launch': ['MUS-03', 'MUS-01', 'MUS-02'],
    'new_character': ['LORE-01', 'LORE-02', 'LORE-03'],
    'feature_build': ['DEV-01', 'DEV-02', 'DEV-03', 'GOV-01'],
    'refine_loop': ['AGT-01', 'AGT-02'],
}
PROTOCOL = NL.join([
    '# SELF-PROPELLED PROMPT [@ID@ - @TITLE@] (project: @PROJECT@)',
    'ROLE: @ROLE@',
    'TASK: @TASK@',
    'OUTPUT FORMAT: @OUT@',
    '',
    'AUTONOMOUS PROTOCOL',
    '0. INTAKE: Missing inputs: @MISSING@. Infer reasonable values from project context and memory and list each assumption. Ask me only if a wrong guess would be costly or unsafe.',
    '1. PLAN: State a 3-line plan. Do not wait for approval.',
    '2. DRAFT: Produce the output in the exact format above.',
    '3. SELF-EVALUATE: Score the draft 1-5 on each criterion:',
    '@RUBRIC@',
    '4. REVISE: If any score is below @T@, fix only the failing criteria and re-score. Repeat up to @N@ rounds. Stop early when all scores are @T@ or higher.',
    '5. DELIVER: Final output first, then scores, assumptions, and iterations used.',
    '6. LOG: Append one JSON line with id, scores, iterations, assumptions.',
    '7. PROPEL: Suggest the best next prompt from the library by ID and pre-fill its inputs from this result.',
    '',
    'GUARDRAILS: Never invent canon or facts; mark unknowns. Flag anything touching credentials, money, or external actions for my approval first.',
])

_LIB_CACHE = None
LOAD_ERROR = None


def _one_line(value):
    return ''.join(ch if ch.isprintable() else ' ' for ch in str(value))


def _pairs_hook(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key ' + repr(key))
        out[key] = value
    return out


def _validate_id(pid, label=None):
    prefix = (label + ': ') if label else ''
    if not isinstance(pid, str) or not pid:
        raise ValueError(prefix + 'prompt id must be a non-empty string')
    if len(pid) > 128:
        raise ValueError(prefix + 'invalid id ' + repr(pid[:40]) + '...: exceeds 128 characters')
    if not pid.isascii():
        raise ValueError(prefix + 'invalid id ' + repr(pid) + ': must be ASCII')
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in pid):
        raise ValueError(prefix + 'invalid id ' + repr(pid) + ': control characters are not allowed')
    if '/' in pid or '\\' in pid or '..' in pid or pid == '.':
        raise ValueError(prefix + 'invalid id ' + repr(pid) + ': path characters are not allowed')
    if not re.fullmatch(r'[A-Za-z0-9._-]+', pid):
        raise ValueError(
            prefix + 'invalid id ' + repr(pid) + ': allowed characters are A-Z, a-z, 0-9, dot, underscore, hyphen'
        )


def _validate_entry(pid, entry, label):
    if not isinstance(entry, dict):
        raise ValueError(label + ': entry ' + repr(pid) + ' must be a map')
    unknown = sorted(set(entry) - set(REQUIRED_FIELDS))
    if unknown:
        raise ValueError(label + ': entry ' + repr(pid) + ' has unknown field ' + repr(unknown[0]))
    for field in REQUIRED_FIELDS:
        if field not in entry:
            raise ValueError(label + ': entry ' + repr(pid) + ' is missing field ' + repr(field))
    for field in ('project', 'title', 'role', 'task', 'output'):
        value = entry[field]
        if not isinstance(value, str):
            raise ValueError(label + ': entry ' + repr(pid) + ' field ' + repr(field) + ' must be a string')
        if not value.strip():
            raise ValueError(label + ': entry ' + repr(pid) + ' field ' + repr(field) + ' must not be empty')
    rubric = entry['rubric']
    if not isinstance(rubric, list) or not rubric:
        raise ValueError(
            label + ': entry ' + repr(pid) + ' field \'rubric\' must be a non-empty list of strings'
        )
    for item in rubric:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(
                label + ': entry ' + repr(pid) + ' field \'rubric\' must be a non-empty list of strings'
            )


def load_library(path=None):
    path = pathlib.Path(path) if path is not None else HERE / CATALOG_NAME
    label = _one_line(str(path))
    try:
        size = path.stat().st_size
    except OSError:
        raise ValueError(label + ': catalog file is missing or unreadable') from None
    if size == 0:
        raise ValueError(label + ': catalog file is empty')
    if size > MAX_CATALOG_BYTES:
        raise ValueError(label + ': catalog file is too large (max ' + str(MAX_CATALOG_BYTES) + ' bytes)')
    try:
        text = path.read_text(encoding='utf-8')
    except UnicodeDecodeError:
        raise ValueError(label + ': catalog file is not valid UTF-8') from None
    except OSError:
        raise ValueError(label + ': catalog file is missing or unreadable') from None
    try:
        data = json.loads(text, object_pairs_hook=_pairs_hook)
    except json.JSONDecodeError as exc:
        raise ValueError(label + ': invalid JSON at line ' + str(exc.lineno) + ' column ' + str(exc.colno)) from None
    except ValueError as exc:
        raise ValueError(label + ': ' + _one_line(exc)) from None
    if not isinstance(data, dict):
        raise ValueError(label + ': catalog must be a JSON object')
    if not data:
        raise ValueError(label + ': catalog is empty')
    for pid, entry in data.items():
        _validate_id(pid, label)
        _validate_entry(pid, entry, label)
    return data


def _get_library():
    global _LIB_CACHE, LOAD_ERROR
    if 'LIB' in globals():
        return globals()['LIB']
    if _LIB_CACHE is None:
        try:
            _LIB_CACHE = load_library()
            LOAD_ERROR = None
            globals()['LIB'] = _LIB_CACHE
        except ValueError as exc:
            LOAD_ERROR = str(exc)
            raise
    return _LIB_CACHE


def __getattr__(name):
    if name == 'LIB':
        return _get_library()
    raise AttributeError(name)


def _validate_values(values):
    if values is None:
        return {}
    if not isinstance(values, dict):
        raise ValueError('values must be a map')
    for key, value in values.items():
        if not isinstance(key, str) or not key:
            raise ValueError('values key must be a non-empty string: ' + repr(key))
        if not isinstance(value, str):
            raise ValueError('values[' + repr(key) + '] must be a string')
    return values


def _require_prompt(pid):
    if not isinstance(pid, str):
        raise ValueError('prompt id must be a string')
    _validate_id(pid)
    library = _get_library()
    if pid not in library:
        raise ValueError('unknown prompt id: ' + repr(pid))
    return library[pid]


def compile_prompt(pid, values=None):
    template = _require_prompt(pid)
    values = _validate_values(values)
    task = template['task']
    placeholders = set(re.findall(r'{([a-z_]+)}', task))
    if values:
        task = re.sub(r'\{([^{}]+)\}', lambda match: values.get(match.group(1), match.group(0)), task)
    missing = sorted(placeholders - set(values))
    rubric = NL.join('   ' + str(i + 1) + '. ' + r for i, r in enumerate(template['rubric']))
    subs = {
        '@ID@': pid,
        '@TITLE@': template['title'],
        '@PROJECT@': template['project'],
        '@ROLE@': template['role'],
        '@TASK@': task,
        '@OUT@': template['output'],
        '@MISSING@': ', '.join(missing) or 'none',
        '@RUBRIC@': rubric,
        '@T@': str(THRESHOLD),
        '@N@': str(MAX_ITERS),
    }
    return re.sub(r'@[A-Z]+@', lambda match: subs.get(match.group(0), match.group(0)), PROTOCOL)


def compile_chain(name, values=None):
    if not isinstance(name, str):
        raise ValueError('chain name must be a string')
    if name not in CHAINS:
        raise ValueError('unknown chain: ' + repr(name))
    return (NL * 2 + '---' + NL * 2).join(compile_prompt(p, values) for p in CHAINS[name])


def _write_atomic(path, text):
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix='.' + path.name + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def compile_all():
    library = _get_library()
    files = {pid + '.md': compile_prompt(pid) for pid in library}
    for chain in CHAINS:
        files['chain_' + chain + '.md'] = compile_chain(chain)
    out_dir = HERE / 'compiled'
    out_dir.mkdir(exist_ok=True)
    for name in sorted(files):
        _write_atomic(out_dir / name, files[name])


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if len(args) != 1:
        print('Error: expected one argument: all, <ID>, or <chain>', file=sys.stderr)
        return 1
    arg = args[0]
    if arg.startswith('-'):
        print('Error: unknown option: ' + _one_line(arg), file=sys.stderr)
        return 1
    try:
        if arg == 'all':
            compile_all()
        elif arg in CHAINS:
            print(compile_chain(arg))
        else:
            print(compile_prompt(arg))
    except (ValueError, OSError) as exc:
        print('Error: ' + _one_line(str(exc)), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
