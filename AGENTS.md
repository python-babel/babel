# Babel conventions for coding agents

Babel is a pure-Python internationalization library:
locale data and formatting built on Unicode CLDR (`babel/*.py`),
and gettext catalog tooling with the `pybabel` CLI (`babel/messages/`).
It has virtually no runtime dependencies (only `tzdata` on Windows) and a great many downstream users,
so compatibility and small, reviewable diffs matter more than cleverness.

[CONTRIBUTING.md](CONTRIBUTING.md), [docs/dev.rst](docs/dev.rst) and [SECURITY.md](SECURITY.md) are the project's rules.
This file adds what reviewers keep asking for that linters don't catch.
If a rule here blocks the task (it needs a breaking API change, or a fix in CLDR itself),
stop and say so instead of working around it.

Before finishing, reread your diff and cut:

- code the task didn't ask for (options, abstractions, drive-by fixes)
- handling for states that can't happen
- tests beyond the fewest that prove the change
- comments that narrate the code

## Setup and checks

```sh
pip install -e '.[dev]'              # in a virtualenv, Python 3.9+
make import-cldr                     # download CLDR to cldr/, generate babel/global.dat and babel/locale-data/*.dat
make test                            # import-cldr, then the whole test suite
python -m pytest tests/test_dates.py babel/dates.py   # a subset; docstring doctests in babel/ are collected too
pre-commit run --all-files           # ruff check and file hygiene, as in CI
make -C docs doctest SPHINXOPTS=-W   # after touching docs/*.rst; needs docs/requirements.txt
```

- Nothing works before `make import-cldr`: the locale data is generated, gitignored, and never edited or committed.
  To change what it contains, change `scripts/import_cldr.py` and re-run the import.
- CI runs CPython 3.9 to 3.15 and PyPy on Linux, macOS and Windows.
  No syntax or stdlib newer than 3.9 (no `match`, no runtime `X | Y`; annotations are fine under `from __future__ import annotations`),
  and no assumptions about path separators, line endings or the default file encoding.
- CI runs `ruff check`, not a formatter.
  Match the surrounding style; don't reformat.
- Back a performance claim with before and after numbers from `tests/benchmarks/` (needs `pytest-benchmark`).

## CLDR and reference behaviour

- Never patch, special-case or work around CLDR data in Babel.
  If the data is wrong, say so and point at the upstream CLDR ticket; fix only how Babel imports or interprets it.
- Don't change the CLDR version as part of another change.
- The references are UTS #35 (LDML) and ICU for locale formatting and parsing,
  and GNU gettext for PO/MO files and the `pybabel` commands.
  When changing behaviour, cite the spec section or the reference tool's output in the PR.
- Avoid asserting locale data that a CLDR update is likely to change;
  test the logic with stable data, not the data itself.
- Text is `str` internally.
  Encode and decode explicitly at boundaries, UTF-8 by default, always overridable.
- Timezone objects may come from `zoneinfo` or `pytz`; support both, depend on neither behaviour exclusively.
  Use UTC where possible, and never use local time without knowing its zone.
- `import datetime`, never `from datetime import …`; the tests' time freezing relies on it.

## Compatibility and safety

- Every name without a leading underscore in `babel.*` can be considered a public API.
  So are `pybabel` options and config keys, the `babel.extractors` and `babel.checkers` entry points,
  and the exact PO/POT/MO output.
  Don't change signatures, return types, raised exception types or output unless the task is that change.
- Deprecate instead of removing: keep it working and `warnings.warn(…, DeprecationWarning, stacklevel=2)`,
  as the existing deprecations do.
- New helpers are private (`_name`) unless the task is to add public API.
  New parameters are keyword-only (`*,`) with a default that preserves current behaviour.
- No new runtime dependencies.
  `pytz`, `jinja2` and `setuptools` are optional integrations that only the `dev` extra installs;
  import them lazily or behind a guard.
- Read the threat model in SECURITY.md before touching parsing, extraction, catalog or path handling,
  and don't widen what it lists as trusted input.
  Never put details of a suspected vulnerability in a public issue, commit or PR; SECURITY.md says how to report it.

## Scope

- Do only what the task asks.
  No speculative options or abstractions; every new parameter needs a caller now.
- Check first that the problem still exists on `master` and isn't already covered by an open PR.
- Don't touch lines you aren't changing: no reformatting, re-wrapping, quote changes or import reordering.
- Mention unrelated problems in your summary or PR description; don't fix them.
- Search for an existing helper, fixture or constant before writing one.
  Reuse or extend it, and follow established patterns even if you'd do it differently.
- Don't copy-paste logic you add; extract it.
  Leave existing duplication alone.
- Delete what your change makes unused.
  No commented-out code or debug output.
- No pass-through functions, wrappers that add nothing, or classes where a function will do.
- Fix problems where they originate; don't change library code to suit a test.

## Errors

- Bad caller input (locale identifiers, patterns, numbers, dates, catalogs)
  should preferably raise the API's existing documented exception, not a stray `KeyError` or `AttributeError`.
  Don't introduce a new exception type where one fits, and subclass what callers already catch.
- Past that boundary, fail loudly on impossible states.
  Don't return `None` or an empty value, or warn and continue, to hide one.
- Access required data directly (`d["key"]`), not via `.get()`, and skip checks the types already rule out.
- Never swallow exceptions.
  Catch the narrowest type around only the failing code, then handle it or re-raise chained to the original.
- `0`, `""`, `[]` and `False` are values; test for `None` explicitly.
- Do cleanup in `finally` or a context manager.

## Names and types

- Names say what the thing does or holds, in the surrounding code's (and CLDR's or gettext's) vocabulary.
  When behaviour changes, rename everywhere, including tests, docs and messages.
- Annotate new and changed functions, starting the module with `from __future__ import annotations`.
- Types match reality: nothing optional that is never absent, no `Any` where a real type is known.
  Use a frozen dataclass, `NamedTuple` or `TypedDict` for new structured data, not a loose dict or tuple.
- Don't add `noqa` or `type: ignore` to get green; restructure.
  If a suppression is unavoidable, scope it to one rule and comment why.
- Prefer early returns to nesting, and the precise stdlib tool (`str.partition`, `removeprefix`, `defaultdict`, `itertools`, etc.).

## Comments and docs

- Comment only the non-obvious why (workarounds, spec references, magic values); never narrate the code.
- Public functions have Sphinx-style docstrings (`:param name:`) with a short doctest example; pytest runs them.
  Private helpers need no docstring that restates the name.
- When behaviour changes, update or delete the comments, docstrings and `docs/*.rst` describing the old one.
  New `pybabel` options go in `docs/cmdline.rst`.
  Moved code keeps its comments.
- Claim nothing the code doesn't guarantee, in comments, commits or PR descriptions.
  Verify that every API, option and spec section you mention exists.
- Resolve TODOs you create; keep TODOs whose problem still exists.
- Error messages name what failed and include the bad value.

## Tests

- Write the fewest tests that prove the change, usually one or two.
  Add a case only for a behaviour the change actually affects, never for an equivalent input.
  Branch coverage is not a goal.
- Tests are plain pytest functions under `tests/`, mirroring the module tested.
  Extend an existing test of the same path, or its `parametrize` list, before adding a sibling.
- Every test must be able to fail; for a bug fix, confirm it fails without the fix.
- Test through the public function or the `pybabel` command.
  Prefer asserting the whole result, unless it is too large or complex.
- Assert exception types, not message wording.
- Parametrize cases that share setup and assertions; if the body branches on the parameter, split it.
- Don't mock Babel's own code.
  For time, use the `frozen_time` fixture or `tests/freeze_time.py`; for timezones, the `timezone_getter` fixture;
  for filesystem work, `tmp_path`.
  No sleeps, no network, no state leaking through globals or `os.environ`.
- `@pytest.mark.all_locales` runs a test once per locale; use it only for invariants that must hold for all of them.
- Change or delete an existing assertion only when the task changes that behaviour, and say so in your summary;
  never to get a test passing.

## Commits and PRs

When the task includes committing or opening a PR:

- One logical change per commit, one topic per PR; moves, renames and refactors go in separate, earlier commits.
- Commit subjects are imperative and accurate, optionally prefixed with the area (`Dates: …`, `Messages: …`, `Docs: …`).
- Rebase on `master` rather than merging it in.
- Don't edit `CHANGES.rst` or `AUTHORS`; maintainers update them at release time.
- Only open PRs or issues backed by a real need or an existing issue;
  don't mine the codebase for hypothetical corner cases to file unsolicited PRs or issues
  (suspected security issues go privately via `SECURITY.md`).
- PR description: why the change exists, where it came from (an existing issue or a real problem hit),
  every behaviour change (including incidental ones), how you tested it and what you didn't.
  Keep it short.
- Say in the PR description that the change was AI-assisted and with which tools and models,
  and make sure a human has read and run it before requesting review.
- Don't post AI-generated comments or reviews on GitHub issues or PRs without a human writing or explicitly owning them.
- Before requesting review, run linters and the affected tests and get them green.
- When addressing review feedback, fix every instance of the flagged pattern.
