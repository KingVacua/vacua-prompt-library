# vacua-prompt-library

VacuaInterval prompt library plus Propel, a small engine that compiles each template into a self-propelled prompt (intake, plan, draft, self-evaluate, revise, deliver, log, propel).

## Usage

- `python propel.py MUS-01` prints one compiled prompt.
- `python propel.py song_launch` prints one prompt chain.
- `python propel.py all` writes the `compiled/` folder.
- `python run_prompt.py MUS-03 --set blurb="New track out Friday"` runs one template.
- `python propel.py --help` and `python run_prompt.py --help` print usage.

Bad arguments, unknown prompt ids, and bad catalog files print one `Error: ...` line and exit 1, with no usage dump and no prompt run. The catalog `vacua_prompt_library.json` is validated on load: missing, empty, corrupt, oversized, wrong-shape, duplicate or invalid ids, unknown fields, and wrong field types are refused. Ids are ASCII `[A-Za-z0-9._-]`, max 128 characters, and not `.` or `..`.

The run log is deterministic for the same input: each line contains `id`, `scores`, and `iterations`, with no timestamp. `runner.run` writes only the given `log_path`; `propel.py all` writes only `compiled/`.

To add a template, add an entry to vacua_prompt_library.json with project, title, role, task, output, and rubric. No other fields are allowed.

Tests: `pytest -q` uses fake transports only; it needs no network and no model keys.
