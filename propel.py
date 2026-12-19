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
MAX_PROMPTS = 1000
MAX_BODY_CHARS = 20_000
MAX_TITLE_CHARS = 200
MAX_LINE_CHARS = 20_000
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

HIDDEN_CHARS = {
    '\u200b': 'zero-width space',
    '\u200c': 'zero-width non-joiner',
    '\u200d': 'zero-width joiner',
    '\u2060': 'word joiner',
    '\ufeff': 'byte-order mark',
    '\u202a': 'left-to-right embedding',
    '\u202b': 'right-to-left embedding',
    '\u202c': 'pop directional formatting',
    '\u202d': 'left-to-right override',
    '\u202e': 'right-to-left override',
    '\u2066': 'left-to-right isolate',
    '\u2067': 'right-to-left isolate',
    '\u2068': 'first strong isolate',
    '\u2069': 'pop directional isolate',
    '\u200e': 'left-to-right mark',
    '\u200f': 'right-to-left mark',
    '\u061c': 'Arabic letter mark',
}
SYSTEM_LINE_RE = re.compile(
    r'(?im)^\s*(?:system|developer|assistant)\s*[:>]|^\s*<\s*(?:system|developer|assistant)\s*>'
)
EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
SECRET_PATTERNS = [
    ('private_key', re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----')),
    ('github_token', re.compile(r'ghp_[A-Za-z0-9]{20,}')),
    ('sk_key', re.compile(r'sk-[A-Za-z0-9_-]{8,}')),
    ('aws_access_key', re.compile(r'AKIA[0-9A-Z]{16}')),
    ('bearer_token', re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._-]{12,}')),
    (
        'api_key',
        re.compile(
            r'(?i)\b(?:api[_-]?key|apikey|secret[_-]?key|access[_-]?token)\b\s*[:=]\s*["\']?[A-Za-z0-9_\-]{12,}'
        ),
    ),
    (
        'base64_blob',
        re.compile(
            r'(?<![A-Za-z0-9+/=])(?!([A-Za-z0-9+/])\1+(?![A-Za-z0-9+/=]))'
            r'[A-Za-z0-9+/]{64,}={0,2}(?![A-Za-z0-9+/=])'
        ),
    ),
]


def _one_line(value):
    text = ''.join(ch if ch.isprintable() else ' ' for ch in str(value))
    for _, pattern in SECRET_PATTERNS:
        text = pattern.sub('[redacted]', text)
    return EMAIL_RE.sub('[redacted]', text)


def check_secrets(text, label='prompt'):
    """Refuse secret-shaped text with one plain message that does not echo it."""
    if not isinstance(text, str):
        return
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            raise ValueError(_one_line(label) + ': secret-like text is not allowed (' + name + ')')


def check_hidden(text, label='prompt'):
    """Refuse hidden characters, HTML comments and system-instruction lines."""
    if not isinstance(text, str):
        return
    for ch in text:
        if ch in HIDDEN_CHARS:
            raise ValueError(
                _one_line(label)
                + ': hidden text is not allowed (' + HIDDEN_CHARS[ch] + ', U+%04X)' % ord(ch)
            )
    if '<!--' in text or '-->' in text:
        raise ValueError(_one_line(label) + ': HTML comments are not allowed')
    if SYSTEM_LINE_RE.search(text):
        raise ValueError(_one_line(label) + ': a system-instruction line is not allowed')


def check_text(text, label='prompt'):
    check_hidden(text, label)
    check_secrets(text, label)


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


def _check_bounds(pid, field, value, label):
    if field == 'title':
        if '\n' in value or '\r' in value:
            raise ValueError(label + ': entry ' + repr(pid) + ' field ' + repr(field) + ' must be one line')
        if len(value) > MAX_TITLE_CHARS:
            raise ValueError(
                label + ': entry ' + repr(pid) + ' field ' + repr(field)
                + ' is too long (max ' + str(MAX_TITLE_CHARS) + ' characters)'
            )
    elif len(value) > MAX_BODY_CHARS:
        raise ValueError(
            label + ': entry ' + repr(pid) + ' field ' + repr(field)
            + ' is too long (max ' + str(MAX_BODY_CHARS) + ' characters)'
        )
    for line in value.splitlines() or [value]:
        if len(line) > MAX_LINE_CHARS:
            raise ValueError(
                label + ': entry ' + repr(pid) + ' field ' + repr(field)
                + ' has a line longer than ' + str(MAX_LINE_CHARS) + ' characters'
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
        field_label = label + ': entry ' + repr(pid) + ' field ' + repr(field)
        _check_bounds(pid, field, value, label)
        check_text(value, field_label)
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
        item_label = label + ': entry ' + repr(pid) + ' field \'rubric\' item'
        _check_bounds(pid, 'rubric', item, label)
        check_text(item, item_label)


def _safe_label(path):
    name = path.name if isinstance(path, pathlib.Path) else pathlib.Path(str(path)).name
    return _one_line(name or 'catalog')


def load_library(path=None):
    path = pathlib.Path(path) if path is not None else HERE / CATALOG_NAME
    label = _safe_label(path)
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
    if len(data) > MAX_PROMPTS:
        raise ValueError(label + ': catalog has too many prompts (max ' + str(MAX_PROMPTS) + ')')
    for pid, entry in data.items():
        _validate_id(pid, label)
        _validate_entry(pid, entry, label)
    return data


def validate_prompt_parts(pid, title, body):
    _validate_id(pid)
    if not isinstance(title, str) or not title.strip():
        raise ValueError('prompt title must be a non-empty string')
    if '\n' in title or '\r' in title:
        raise ValueError('prompt title must be one line')
    if len(title) > MAX_TITLE_CHARS:
        raise ValueError('prompt title is too long (max ' + str(MAX_TITLE_CHARS) + ' characters)')
    check_text(title, 'prompt ' + repr(pid) + ' title')
    if not isinstance(body, str) or not body:
        raise ValueError('prompt body must be a non-empty string')
    if len(body) > MAX_BODY_CHARS:
        raise ValueError('prompt body is too long (max ' + str(MAX_BODY_CHARS) + ' characters)')
    for line in body.splitlines() or [body]:
        if len(line) > MAX_LINE_CHARS:
            raise ValueError('prompt body has a line longer than ' + str(MAX_LINE_CHARS) + ' characters')
    check_text(body, 'prompt ' + repr(pid) + ' body')


def _markdown_fence(body):
    longest = max((len(match.group(0)) for match in re.finditer(r'`+', body)), default=0)
    return '`' * max(3, longest + 1)


def write_markdown_prompt(path, pid, title, body):
    """Write one prompt as safe Markdown with JSON front matter and a long fence."""
    path = pathlib.Path(path)
    validate_prompt_parts(pid, title, body)
    front = json.dumps(
        {'id': pid, 'title': title},
        sort_keys=True,
        ensure_ascii=True,
        separators=(',', ':'),
    )
    fence = _markdown_fence(body)
    content = (
        '---\n' + front + '\n---\n'
        + fence + 'text\n'
        + body + ('' if body.endswith('\n') else '\n')
        + fence + '\n'
    )
    data = content.encode('utf-8')
    if len(data) > MAX_CATALOG_BYTES:
        raise ValueError(_safe_label(path) + ': Markdown prompt file is too large (max ' + str(MAX_CATALOG_BYTES) + ' bytes)')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix='.' + path.name + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_markdown_prompt(path):
    """Read a bounded Markdown prompt with strict JSON front matter and one fence."""
    path = pathlib.Path(path)
    label = _safe_label(path)
    try:
        size = path.stat().st_size
    except OSError:
        raise ValueError(label + ': prompt file is missing or unreadable') from None
    if size == 0:
        raise ValueError(label + ': prompt file is empty')
    if size > MAX_CATALOG_BYTES:
        raise ValueError(label + ': prompt file is too large (max ' + str(MAX_CATALOG_BYTES) + ' bytes)')
    try:
        text = path.read_text(encoding='utf-8')
    except UnicodeDecodeError:
        raise ValueError(label + ': prompt file is not valid UTF-8') from None
    except OSError:
        raise ValueError(label + ': prompt file is missing or unreadable') from None
    marker = '---\n'
    if not text.startswith(marker):
        raise ValueError(label + ': invalid front matter: must start with ---')
    end = text.find('\n---\n', len(marker))
    if end == -1:
        raise ValueError(label + ': invalid front matter: missing closing delimiter')
    raw_front = text[len(marker):end]
    remainder = text[end + len('\n---\n'):]
    try:
        front = json.loads(raw_front, object_pairs_hook=_pairs_hook)
    except json.JSONDecodeError:
        raise ValueError(label + ': invalid front matter: not valid JSON') from None
    except ValueError as exc:
        raise ValueError(label + ': invalid front matter: ' + _one_line(exc)) from None
    if not isinstance(front, dict) or set(front) != {'id', 'title'}:
        raise ValueError(label + ': invalid front matter: must contain exactly id and title')
    pid = front['id']
    title = front['title']
    if not isinstance(pid, str) or not isinstance(title, str):
        raise ValueError(label + ': invalid front matter: id and title must be strings')
    first_nl = remainder.find('\n')
    opening = remainder[:first_nl] if first_nl != -1 else ''
    match = re.fullmatch(r'(`{3,})text?', opening)
    if first_nl == -1 or not match:
        raise ValueError(label + ': Markdown prompt must have one fenced block after front matter')
    fence = match.group(1)
    body_region = remainder[first_nl + 1:]
    closing = re.search(r'(?m)^' + re.escape(fence) + r'$', body_region)
    if not closing:
        raise ValueError(label + ': Markdown prompt has no closing fence')
    body = body_region[:closing.start()]
    if body_region[closing.end():].strip():
        raise ValueError(label + ': Markdown prompt has text after the closing fence')
    validate_prompt_parts(pid, title, body)
    return {'id': pid, 'title': title, 'body': body}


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
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def compile_all():
    library = _get_library()
    files = {}
    for pid in sorted(library):
        files[pid + '.md'] = (pid, library[pid]['title'], compile_prompt(pid))
    for chain in CHAINS:
        files['chain_' + chain + '.md'] = ('chain_' + chain, 'Chain ' + chain, compile_chain(chain))
    for name in sorted(files):
        pid, title, body = files[name]
        validate_prompt_parts(pid, title, body)
    out_dir = HERE / 'compiled'
    out_dir.mkdir(exist_ok=True)
    for name in sorted(files):
        pid, title, body = files[name]
        write_markdown_prompt(out_dir / name, pid, title, body)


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
