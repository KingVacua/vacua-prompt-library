#!/usr/bin/env python3
"""Propel: compiles library templates into self-propelled prompts."""
import json, re, sys, pathlib
HERE = pathlib.Path(__file__).parent
LIB = json.load(open(HERE / 'vacua_prompt_library.json'))
THRESHOLD, MAX_ITERS = 4, 3
NL = chr(10)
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

def compile_prompt(pid, values=None):
    t = LIB[pid]
    task = t['task']
    for k, v in (values or {}).items():
        task = task.replace('{' + k + '}', str(v))
    missing = sorted(set(re.findall(r'{([a-z_]+)}', task)))
    rubric = NL.join('   ' + str(i + 1) + '. ' + r for i, r in enumerate(t['rubric']))
    subs = {'@ID@': pid, '@TITLE@': t['title'], '@PROJECT@': t['project'], '@ROLE@': t['role'],
            '@TASK@': task, '@OUT@': t['output'], '@MISSING@': ', '.join(missing) or 'none',
            '@RUBRIC@': rubric, '@T@': str(THRESHOLD), '@N@': str(MAX_ITERS)}
    out = PROTOCOL
    for k, v in subs.items():
        out = out.replace(k, v)
    return out

def compile_chain(name, values=None):
    return (NL * 2 + '---' + NL * 2).join(compile_prompt(p, values) for p in CHAINS[name])

def compile_all():
    d = HERE / 'compiled'
    d.mkdir(exist_ok=True)
    for pid in LIB:
        (d / (pid + '.md')).write_text(compile_prompt(pid))
    for c in CHAINS:
        (d / ('chain_' + c + '.md')).write_text(compile_chain(c))

if __name__ == '__main__':
    a = sys.argv[1] if len(sys.argv) > 1 else ''
    if a == 'all':
        compile_all()
    elif a in CHAINS:
        print(compile_chain(a))
    elif a in LIB:
        print(compile_prompt(a))
    else:
        print('usage: propel.py all | <ID> | <chain>')
