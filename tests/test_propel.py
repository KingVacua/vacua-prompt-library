import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import propel

REQUIRED = {'project', 'title', 'role', 'task', 'output', 'rubric'}


def test_templates_have_required_fields():
    for pid, t in propel.LIB.items():
        assert REQUIRED <= set(t), pid
        assert t['rubric'], pid


def test_all_templates_compile():
    for pid in propel.LIB:
        out = propel.compile_prompt(pid)
        assert 'AUTONOMOUS PROTOCOL' in out, pid
        assert '@' not in out, pid


def test_chains_reference_real_ids():
    for name, ids in propel.CHAINS.items():
        for pid in ids:
            assert pid in propel.LIB, (name, pid)


def test_values_fill_placeholders():
    out = propel.compile_prompt('MUS-03', {'blurb': 'Test blurb'})
    assert 'Test blurb' in out
    assert 'Missing inputs: none' in out
