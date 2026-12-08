#!/usr/bin/env python3
"""Run one library template end to end against a real model.

Usage: python run_prompt.py MUS-03 --set blurb="New track out Friday"
Needs PROPEL_API_KEY and PROPEL_MODEL in the environment (optional: PROPEL_PROVIDER, PROPEL_BASE_URL).
"""
import argparse
import sys

import adapter
import runner


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('pid')
    p.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    p.add_argument('--log', default='propel_log.jsonl')
    p.add_argument('--no-eval', action='store_true')
    args = p.parse_args(argv)
    values = dict(item.split('=', 1) for item in args.set)
    model_fn = adapter.make_model_fn()
    evaluator_fn = None if args.no_eval else adapter.make_evaluator_fn(model_fn)
    result = runner.run(args.pid, values, model_fn, evaluator_fn, log_path=args.log)
    print(result['text'])
    print('scores=' + str(result['scores']) + ' iterations=' + str(result['iterations']), file=sys.stderr)


if __name__ == '__main__':
    main()
