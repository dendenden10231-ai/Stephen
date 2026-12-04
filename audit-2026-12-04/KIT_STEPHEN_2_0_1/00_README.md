# Independent audit — `helix-adapter` 2.0.1 (published on PyPI)

Prepared 2026-12-04 (UTC). Everything in this folder was produced locally against the published
artefact; no deployment, no live model, no paid API and no third-party service was contacted.

## What was audited

| item | value |
|---|---|
| distribution | `helix-adapter` 2.0.1 |
| wheel | `helix_adapter-2.0.1-py3-none-any.whl`, 108 033 bytes |
| wheel sha256 | `97221b86be2393f65050e47976667baf11542a828617e4cacac8ef333b286c67` |
| sdist | `helix_adapter-2.0.1.tar.gz`, 198 761 bytes |
| sdist sha256 | `44b3ab95dddee73affc12144c5dbd532b82edb469a7ea30ff50147c89301cb73` |
| metadata used | `License: Apache-2.0`, `Requires-Python: >=3.12`, `Requires-Dist: cedar_python>=0.1.4,<0.2`, `openai` |
| installed package | per-file sha256 recorded in `evidence/initial/run_03/results.json` → `package_identity`; each round also records its own `package_sha256` map |

## Environment

```
Python 3.12.10 (tags/v3.12.10:0cc8128, Apr  8 2025, 12:21:36) [MSC v.1943 64 bit (AMD64)]
platform: win32 (Windows 11 x64)
cedar-python 0.1.4, openai, httpx/h11/anyio as resolved by pip at install time
full dependency table: evidence/initial/run_03/results.json -> environment.distributions
```

## Method

1. Wheel and sdist downloaded, hashed, unpacked; installed into a dedicated venv (nothing from the
   developer environment reused).
2. Probes import the **installed** package only. Model responses, tool callbacks and upstream HTTP
   responses are synthetic fixtures defined inside the harness — no external model was called.
3. Isolation inside the process: `os.environ.clear()` with a synthetic `HOME`/`USERPROFILE` under the
   run directory, working directory moved into the run directory, and a `sys.addaudithook` guard that
   raises on `socket.*`, `subprocess.Popen`, `os.system/exec/spawn`, on reading outside the audited
   package, and on writing outside the run directory (`.env` is refused outright). Every
   `results.json` records `blocked_operations` — it is empty in all runs, which is what makes
   "no network was used" a measurement rather than an assertion.
4. This is a Python-level audit hook, **not** an OS sandbox or a VM.
5. Each harness was executed in three separate processes. The failing case-id sets are identical in
   every process, and the control cases in the same probe pass, so the difference comes from the
   input, not from the instrument.
6. `exit_semantics`: a zero exit code means the probes ran without harness errors or blocked
   operations. It does **not** mean the package met its expectations — the per-case field is
   `meets_expectation`.

## Contents

```
00_README.md            this file
01_FINDINGS.md          F01–F25, F28: input / expected / observed / code reference / evidence id
evidence/MANIFEST.txt   sha256 + size of every artefact below
evidence/initial/       audit_runtime.py, run_01..run_03 results.json, verification-runtime.json   (F01–F06)
evidence/probe_extended.py, extended_discovery01/02, extended_repeat1/2   results.json             (F07–F23)
evidence/round3/        probe_round3.py, run_discovery02/results.json                              (F15 re-measure, F24)
evidence/round4/        probe_round4.py, run_discovery01, run_repeat1, run_repeat2/results.json     (F25, F28)
```

To re-run on your side (Python 3.12, the wheel installed):

```
python probe_extended.py --run my_repro_1        # writes run_my_repro_1/results.json
python round3/probe_round3.py --run my_repro_1
python round4/probe_round4.py --run my_repro_1
```

Each run creates a fresh directory and never overwrites an existing one, so reproductions stay
separable from the artefacts in this folder. Compare your `cases[].meets_expectation` against ours.

## Scope, honestly

26 findings are recorded across five areas: the Cedar policy gate, marker validation, session
lifecycle, ledger integrity, and the inference proxy/metering. That is the number of distinct
mechanisms we reproduced, not a claim that the package contains 26 defects.

Not exercised (see the last section of `01_FINDINGS.md`): concurrent writers to one SQLite ledger,
the native Cedar authorizer inside the `cedar_python` wheel, the CLI and the widget/FastAPI surface
end to end, live upstream models, SSE back-pressure beyond one forced failure, Linux, drift scoring
internals, the `research` extra, and any cryptographic review of the chain/Merkle construction.

Two of our own probes were wrong and are documented as such rather than quietly dropped: `F26`
(probe never contained a model proposal, so nothing was measurable — withdrawn, re-measured as
`F28`) and `F27` (a 9-digit timestamp parses on the declared Python floor — downgraded to a note).
Round 2's `F15` was first measured with an instrument that could not exercise the detector; the
corrected instrument is `evidence/round3/probe_round3.py`.
