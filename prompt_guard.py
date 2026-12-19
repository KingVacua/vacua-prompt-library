#!/usr/bin/env python3
"""Prompt safety checker for the VacuaInterval prompt library."""
import hashlib
import json
import pathlib
import sys

import propel

MAX_FILE_BYTES = propel.MAX_CATALOG_BYTES
MAX_CATALOG_BYTES = propel.MAX_CATALOG_BYTES
MAX_PROMPTS = propel.MAX_PROMPTS
MAX_BODY_CHARS = propel.MAX_BODY_CHARS
MAX_TITLE_CHARS = propel.MAX_TITLE_CHARS
MAX_LINE_CHARS = propel.MAX_LINE_CHARS
check_hidden = propel.check_hidden
check_secrets = propel.check_secrets
check_text = propel.check_text
load_markdown_prompt = propel.load_markdown_prompt
write_markdown_prompt = propel.write_markdown_prompt
load_library = propel.load_library
USAGE = 'usage: prompt_guard.py check [path]'


def _library_digest(library):
    payload = json.dumps(
        library,
        sort_keys=True,
        ensure_ascii=True,
        separators=(',', ':'),
    ).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _check_path(path=None):
    path = pathlib.Path(path) if path is not None else propel.HERE / propel.CATALOG_NAME
    if path.suffix.lower() in ('.md', '.markdown'):
        item = load_markdown_prompt(path)
        digest = hashlib.sha256(item['body'].encode('utf-8')).hexdigest()
        return 'OK: prompt ' + item['id'] + ' sha256=' + digest
    library = load_library(path)
    return 'OK: ' + str(len(library)) + ' prompts sha256=' + _library_digest(library)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if not args or args[0] != 'check' or len(args) > 2:
        print('Error: expected check and an optional path', file=sys.stderr)
        return 1
    try:
        print(_check_path(args[1] if len(args) == 2 else None))
    except (ValueError, OSError) as exc:
        print('Error: ' + propel._one_line(str(exc)), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
