#!/usr/bin/env python3
"""Run one library template end to end against a real model.

Usage: python run_prompt.py MUS-03 --set blurb="New track out Friday"
Needs PROPEL_API_KEY and PROPEL_MODEL in the environment (optional: PROPEL_PROVIDER, PROPEL_BASE_URL).
"""
import argparse
import os
import re
import sys

import adapter
import propel
import runner


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def _one_line(value):
    return ''.join(ch if ch.isprintable() else ' ' for ch in str(value))


def _redact(text):
    text = _one_line(text)
    secret = os.environ.get('PROPEL_API_KEY')
    if secret:
        text = text.replace(secret, '[redacted]')
    text = re.sub(r'(?i)(authorization\s*:\s*bearer\s+)\S+', r'\1[redacted]', text)
    text = re.sub(r'(?i)(x-api-key\s*:\s*)\S+', r'\1[redacted]', text)
    return text


def _parse_values(items):
    values = {}
    for item in items:
        if '=' not in item:
            raise ValueError('--set expects KEY=VALUE')
        key, value = item.split('=', 1)
        if not key:
            raise ValueError('--set key must not be empty')
        if not value:
            raise ValueError('--set value for ' + repr(key) + ' must not be empty')
        values[key] = value
    return values


def main(argv=None):
    parser = _ArgumentParser(
        prog='run_prompt.py',
        description='Run one library template end to end against a model.',
    )
    parser.add_argument('pid')
    parser.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    parser.add_argument('--log', default='propel_log.jsonl')
    parser.add_argument('--no-eval', action='store_true')
    try:
        args = parser.parse_args(argv)
    except ValueError as exc:
        print('Error: ' + _redact(str(exc)), file=sys.stderr)
        return 1
    try:
        values = _parse_values(args.set)
        if not args.log:
            raise ValueError('--log must not be empty')
        propel.compile_prompt(args.pid, values)
        model_fn = adapter.make_model_fn()
        evaluator_fn = None if args.no_eval else adapter.make_evaluator_fn(model_fn)
        result = runner.run(args.pid, values, model_fn, evaluator_fn, log_path=args.log)
    except Exception as exc:
        message = str(exc) or type(exc).__name__
        print('Error: ' + _redact(message), file=sys.stderr)
        return 1
    print(result['text'])
    print('scores=' + str(result['scores']) + ' iterations=' + str(result['iterations']), file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
