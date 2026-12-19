# Prompt library adversarial audit

Scope: `propel.py`, `prompt_guard.py`, `vacua_prompt_library.json`, and the existing CI `test` job in `KingVacua/vacua-prompt-library`. Tests use fake data only; no real secret or model call is made.

| Area | Risk found | What changed |
|---|---|---|
| Input | Bad Markdown front matter, wrong types, missing fields, duplicate ids, and ids with spaces or slashes were not all refused cleanly. | `propel.load_library` and `propel.load_markdown_prompt` refuse each case with one `Error:` line. Refused input writes nothing and leaves the old file readable. |
| Hidden instructions | Zero-width characters, right-to-left overrides, a mid-file BOM, HTML comments, and `SYSTEM:`-style lines silently passed. | The loader and `prompt_guard.py check` refuse hidden or bidi characters, HTML comments, and system-instruction lines. |
| Secrets | API key shapes, `ghp_`, `sk-`, `AKIA`, private key blocks, and long base64 blobs were accepted. | `check_secrets` refuses them with one plain line and never echoes the value. A guard test fails if the check is removed. |
| Paste safety | A prompt with three backticks, `$(...)`, a lone `---` line, tabs, or a long line could break Markdown storage. | Compiled `.md` files use JSON front matter and a fence longer than any backtick run in the body. The body stays literal and `load_markdown_prompt` parses it back exactly. |
| Bounds | 2 MiB files, 5,000 prompts, 100,000-character bodies, and 300-character titles were not bounded. | Limits are 1 MiB per file, 1,000 prompts, 20,000 characters per prompt body, 200 characters per title, and 20,000 characters per line. Reads and writes refuse over-limit input plainly. |
| Determinism and reports | Checker reports could include a local path, token, or email address. | Reports show only safe ids or counts plus a SHA-256 digest. Two runs print the same bytes. Errors redact tokens, emails, and directory paths. |
| CI and guards | The new checks were not wired into the existing job. | The existing `test` job keeps its name and gains explicit adversarial-test and checker steps. Guard tests cover the secret and hidden-character checks. No other workflow changed. |

Local evidence: the new `tests/test_adversarial.py` failed 44 times on the old code, then passed 54 tests after the fix. The full local suite passes 160 tests. `python prompt_guard.py check` prints one `OK:` line for the public catalog. No public prompt text changed.

## Rules for prompt authors

1. Add one JSON entry with exactly `project`, `title`, `role`, `task`, `output`, and `rubric`. Use ASCII ids from `A-Z`, `a-z`, `0-9`, dot, underscore, and hyphen. No spaces, slashes, `..`, or leading/trailing path tricks.
2. Keep each title one line and at most 200 characters. Keep each prompt body at most 20,000 characters, each line at most 20,000 characters, and the whole catalog at most 1 MiB with at most 1,000 prompts.
3. Do not add zero-width or bidi control characters, a byte-order mark inside text, HTML comments, or lines that look like `system:`, `developer:`, or `assistant:` instructions.
4. Never put an API key, `ghp_` or `sk-` token, `AKIA` key, private key block, or long base64 blob in a prompt.
5. Shell-looking text such as `$(...)` and Markdown-looking text such as backticks or `---` stay literal. Do not use them to instruct a tool to run a command.
6. Run `python prompt_guard.py check` and `pytest -q` before opening a PR.
