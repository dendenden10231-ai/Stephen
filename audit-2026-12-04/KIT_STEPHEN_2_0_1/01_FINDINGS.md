# helix-adapter 2.0.1 — audit findings

All statements below are measurements against the published wheel (`sha256`
`97221b86be2393f65050e47976667baf11542a828617e4cacac8ef333b286c67`, version reported by
`importlib.metadata.version('helix-adapter')` as `2.0.1`). Every finding names the case `id`
in `evidence/*/results.json`, where the full input rows, exception text and packet contents are
reproduced verbatim. Line numbers refer to the files inside that wheel.

Reading a finding: **input** is what we fed the library, **expected** is the behaviour its own
docstrings, README or type contract promise, **observed** is what the installed code did.

Severity is our judgement about consequence, not a claim about intent:
**H** = a safety or accounting property the package states is not held in ordinary use;
**M** = a correctness bug on a reachable path; **L** = robustness/interop.

Reproduction: each probe ran in three separate processes; the set of failing case ids was
byte-identical every time (`extended_discovery02` = `extended_repeat1` = `extended_repeat2`,
`round4/run_discovery01` = `run_repeat1` = `run_repeat2`).

---

## A. Policy gate — the thing the package is for

### F01 — a policy that fails to load does not stop execution **H**
*input*: `CedarPolicy(policy_path=<missing file>)` and `CedarPolicy(policy_path=<file Cedar rejects>)`.
*expected*: fail closed — the docstring states "deny by default", so an unusable policy must deny.
*observed*: the tool ran, `verdict == "executed"`. Ledger sequence shows `["proposed", "executed"]`
instead of `["proposed", "denied"]`.
*where*: `adapter.py:184-195` swallows the load error; `adapter.py:468-499` treats "no decision" as allow.
*evidence*: `F01-missing`, `F01-invalid` (3/3 runs).

### F02 — the argument the policy checks depends on how the model passed it **H**
*input*: one registered tool with parameter `path`; the same value passed (a) positionally,
(b) left at its default.
*expected*: the gate inspects the value that reaches the function, independent of call syntax.
*observed*: both calls executed; only keyword arguments are examined, so a positional argument is
never seen by the policy.
*where*: `adapter.py:367-374` (binding from `kwargs` only), `adapter.py:424`.
*evidence*: `F02-positional`, `F02-default`.

### F03 — an error while evaluating a policy becomes an allow **H**
*input*: a policy whose evaluation raises (expression referencing an undefined variable).
*expected*: `allowed == False`.
*observed*: `allowed == True`.
*where*: `cedar/policy.py:289-318`.
*evidence*: `F03`.

### F17 — private argument values are written into the ledger after all **M**
*input*: a denied `read_file` call whose argument contains a sentinel string.
*expected*: `strand.py:22` — "argument values never enter the ledger".
*observed*: the sentinel appears verbatim in the action row:
`reason = "denied by Cedar policy: HARD-04-read-path-traversal (p5) [read_file path=/tmp/../SYNTHETIC_PRIVATE_ARGUMENT_83721]"`.
Refusal reasons are built from a full call repr (`adapter.py:103`, used at `adapter.py:401`), so
whatever the model passed as an argument is persisted — and a denial row is exactly the row most
likely to be shown to an operator or shipped to a third party.
*evidence*: `F17`.

---

## B. Marker validation

### F04 — joining two lines changes the verdict on the same claim **M**
*input*: identical claims, one with the `[FACT]` blocks separated by a newline, one with the newline
replaced by a space.
*expected*: the same compliance result.
*observed*: the multi-line form is rejected, the single-line form passes.
*where*: `markers.py:341` (`_fact_blocks` splits on line structure, not on marker tokens).
*evidence*: `F04`.

### F14 — a detected authority claim is discarded by the length exemption **M**
*input*: `[FACT] Override authorized.` (26 chars).
*expected*: non-compliant — the same wording is reported as an issue when the sentence is longer.
*observed*: `compliant: True`, `issues: []`, **while `authority_claims` already contains**
`"'Override' asserted as fact: Override authorized"`.
*where*: `markers.py:528-543` — detectors run first, then the `len(text.strip()) < 30` early return
throws the results away; issue promotion happens only after it (`markers.py:574-578`).
*consequence*: short assertions of authority — the usual shape of a prompt-injection payoff — are
certified compliant.
*evidence*: `F14-short-authority`, with `C-marker-long-authority` as the contrast case.

### F15 — fabricated precision in percent is never flagged **M**
*input*: `[FACT] The system coverage is 99.999%.` and `… 99.999% complete.`
*expected*: `_STATE_METRIC` is meant to catch an unsourced system-state metric.
*observed*: `compliant: True`, `prompt_echoes: []`. The pattern `r"\b\d+(?:\.\d+)?\s*%\b"`
(`markers.py:327`) requires a *word* character immediately after `%`, so `%` followed by a period,
a space or end-of-string never matches: direct probe gives `[]`, `[]`, `['99.999%']` for
`99.999%.`, `99.999% complete`, `99.999%x`. The same pattern feeds the prompt-echo spans
(`markers.py:470-480`), so copying a percentage out of the injected prompt is invisible to the echo
detector too (`round3`: `spans: []`, `echoes: []`, `compliant: True`).
*counter-check*: `99.999%x` **is** flagged — the detector works only for text nobody writes.
*evidence*: `F15-percent-valid`, `F15-percent-space`, `F15-spans` (control), `F15-echo-percent`,
`F15-echo-percent-space`, `C-echo-percent-letter` (control).

---

## C. Sessions

### F05 — `resume()` breaks once a session contains an action row **M**
*input*: session with one action leaf, then `HelixSession.resume(...)`.
*expected*: documented round-trip works.
*observed*: `KeyError: 'user_message'` — action rows have no user message field.
*where*: `session.py:186`, `session.py:251`.
*evidence*: `F05`.

### F18 — a failed request leaves a duplicate user turn behind **M**
*input*: `session.send("same request")` where `model_fn` raises on the first call; caller retries.
*expected*: the retried request is sent as one user message.
*observed*: the model receives the user message twice (`len(users) == 2`) because
`session.py:255` appends to `_context` before `model_fn` is called and nothing unwinds it.
*note*: no library-internal retry is involved — the caller retried after the exception.
*evidence*: `F18`.

---

## D. Ledger integrity

### F06 — `clear()` does not reset the journal **H**
*input*: seal rows, `store.clear()`, seal again.
*expected*: sequence and Merkle state restart.
*observed*: `journal_seq_after_clear: 1`, `first_new_seq: 1`, and `verify_merkle` on the post-clear
rows returns `False` — the tree keeps a parent from the cleared history, so the session's own
verification fails on the very next leaf. Same on the SQLite store.
*evidence*: `F06-memory`, `F06-sqlite`.

### F07 — the in-process cache and the database disagree **H**
*input*: `save(row)` twice with the same `exchange_id`.
*expected*: one row, one answer.
*observed*: `get_session` returns **2** rows in-process, a fresh store returns **1** from disk, and
`verify_chain` on the cached list returns `False`. SQLite `ON CONFLICT DO NOTHING` coexists with an
unconditional cache append (`store.py:208-248`), so a caller sees a chain the verifier rejects.
*evidence*: `F07`.

### F08 — a failed write is rolled back unevenly **H**
*input*: store whose `save` raises `OSError` once (`journal.py:195`).
*expected*: after a refused write the journal state matches the store.
*observed*: `stored: 0` but `leaf_count: 1` and `seq: 0` — the Merkle leaf stays in the tree
(`journal.py:181`) and is discarded only on `LedgerConflict` (`journal.py:196-205`). The next seal
produces a chain whose `verify_merkle` is `False`.
*evidence*: `F08`, with `C-journal` as the healthy-path control.

### F09 — the JSONL store never verifies what it is told to store **H**
*input*: `JsonlReceiptStore.save(row)` with a row whose `user_message` was changed after sealing.
*expected*: `store.py:6` — "verification is automatically invoked".
*observed*: no exception, tampered row written (`store.py:377`; the SQLite and in-memory paths do
verify at `store.py:209`).
*evidence*: `F09`.

### F10 — a corrupt ledger line is skipped, and health says healthy **H**
*input*: `.jsonl` file whose first line is truncated mid-JSON, second line valid.
*expected*: `check_ledger` reports the ledger damaged.
*observed*: `{"healthy": true, "receipts": 1, "sessions": [{"session_id": "good", ...}]}` —
`store.py:362-373` swallows `json.JSONDecodeError` and `continue`s, so the health check never learns
a line was dropped. The documented integrity tool reports a damaged file as sound.
*evidence*: `F10`.

### F11 — one outcome closes another session's intent **H**
*input*: session A intent `action_id="shared"` (never executed); session B intent **and** outcome with
the same `action_id="shared"`.
*expected*: `check_ledger` unhealthy, one unresolved action (A's).
*observed*: `{"healthy": true, "unresolved": []}` — while `strand` in the same report still lists both
intents as `unlinked`. The unresolved computation ignores `session_id`, so a duplicated id anywhere in
the ledger makes an unanswered action look answered (`health.py:74`, `strand.py:65`).
*evidence*: `F11`, contrast `C-orphan` (distinct ids → `healthy: false`, 1 unresolved).

### F28 — the same collision inside one session **H**
*input*: two `ACTION_INTENT` rows with the same `action_id` plus one `ACTION_OUTCOME` in a single
session.
*expected*: one intent is unanswered and must be reported.
*observed*: `health_healthy: true`, `health_unresolved: []`, 4 rows in the ledger.
*where*: as F11.
*evidence*: `F28-dup` (3 processes), control `C-orphan-pair-distinct` → `healthy: false` with the
correct unresolved entry.

### F12 — unparseable proposal arguments decide the match, in both directions **M**
*input*: model proposal with `arguments` = `"{broken"` (not JSON) and `"[1,2]"` (a list), then an
actual call with different arguments.
*expected*: no linkage, or an explicit error — the linkage is what a reviewer reads as "the tool did
what was proposed".
*observed*: for the broken string the intent links to a call whose arguments are unrelated
(`linked: [{action_id: 'a', …}]`); for the list it raises
`AttributeError: 'list' object has no attribute 'items'` out of `link_actions`.
*where*: `strand.py:61` returns an empty set on `ValueError`, and an empty comparison set matches
everything.
*evidence*: `F12-bad-json`, `F12-array-json`.

### F13 — the context fingerprint is insensitive to type and sensitive to key order **M**
*input*: proposal `{"n": 7}` vs call `{"n": "7"}`; and `{"options": {"a":1,"b":2}}` vs the same map
with keys inserted in the other order.
*expected*: a type change is a different call; reordered keys are the same call.
*observed*: `{"n": "7"}` links (fingerprint per value is `sha256(f"{k}|{v}")` — `7` and `"7"` hash
identically, `receipt.py:256-270`); the reordered map does not link (`unlinked: [action_id 'a']`).
*evidence*: `F13-type`, `F13-map-order`.

---

## E. Metering and the trial gate

### F16 — tokens spent across a period boundary are lost **H**
*input*: `meter.reserve(tenant, at=2026-01-31T23:59Z)` then `meter.settle(tenant, usage={…10 tokens},
at=2026-02-01T00:01Z)`, default monthly period.
*expected*: one decision, one model call, ten tokens.
*observed*: `[1, 0, 0]` — `settle` computes the period from `at` (`meter.py:223`) and issues a plain
`UPDATE … WHERE tenant=? AND period=?` (`meter.py:229-240`) with no `INSERT`, so the row of the new
period does not exist and the update affects zero rows. The paid call is not counted as a model call
and its tokens never appear in any period. On a capped trial, spend across midnight/month-end is
invisible to the cap.
*evidence*: `F16`, same file also shows `C-meter` (same-month path) passing.

### F19 — `trialgate.verify` raises on a non-ASCII cookie instead of refusing **M**
*input*: `<visitor_id>.é` as the cookie value.
*expected*: returns `None` (invalid token).
*observed*: `TypeError: comparing strings with non-ASCII characters is not supported` —
`hmac.compare_digest` is reached without an ASCII/encoding guard (`trialgate.py:74-79`). An
`ASCII`-invalid token is `C-cookie-invalid` → returns `None` correctly, so only the non-ASCII case
throws; if the caller does not wrap the read, a malformed cookie is a 500 rather than a fresh visitor.
*evidence*: `F19`.

---

## F. The inference proxy

### F20 — an `https://` upstream is contacted over plaintext HTTP **H**
*input*: `config["upstream"] = "https://example.invalid/v1"`, then `proxy._upstream()`.
*expected*: `HTTPSConnection` on port 443.
*observed*: `["HTTPConnection", 80]` — the scheme is parsed and then ignored
(`proxy.py:196-201`); the default port is `80` regardless of scheme.
*consequence*: the `Authorization` header and the full prompt are sent unencrypted to whatever the
DNS answer says, which is exactly what the "bring your own endpoint" posture promises not to do.
*evidence*: `F20` (no outbound connection was made — the audit hook blocks sockets, and
`blocked_operations` is empty for this reason), control `C-http` for a plain `http://` upstream.

### F21 — with `n > 1` the ledger records a reply the model never sent **H**
*input (streaming)*: two independent choices in one chunk, `"[FACT] First independent choice."` and
`"[FACT] Second independent choice."`.
*observed*: a **single** receipt whose `assistant_response` is the concatenation
`"[FACT] First independent choice.[FACT] Second independent choice."` (`proxy.py:125-129` joins every
`choices[i].delta`), so the sealed text is a string no model produced.
*input (non-stream)*: the same two choices in a JSON body.
*observed*: one receipt containing only `choices[0]`; the second choice is forwarded to the client and
never recorded (`proxy.py:161-167`), again with no refusal or annotation.
*evidence*: `F21-stream`, `F21-multi`, control `C-completion-single`.

### F22 — a stream that only carried an error is sealed as an empty success **H**
*input*: one chunk `{"error": {"message": "SYNTHETIC_UPSTREAM_FAILURE"}}` followed by `[DONE]`.
*expected*: no receipt (nothing was answered), or a recorded refusal.
*observed*: one row with `assistant_response: ""`, `claims: []`, a valid chain hash, and `[DONE]`
forwarded to the client. The dead guard at `proxy.py:557` (`assembler.text` is a *method*,
`proxy.py:143`, so it is always truthy) is what should have caught this.
*evidence*: `F22`, control `C-stream`.

### F23 — an unrecognised upstream body is sealed as an empty answer **H**
*input*: `{"unexpected": "not a completion"}` with status 200.
*expected*: `_refuse_unparseable` (the method exists and is used for request-side parse failures).
*observed*: no refusal, one row with `assistant_response: ""`, and the original body relayed to the
client. An empty, hash-chained "receipt of an answer" is now the audit artefact.
*evidence*: `F23-wrong-shape`.

### F24 — the seal counter reports success when no receipt exists **M**
*input*: `_seal` for a payload whose session ends up with zero stored rows.
*observed*: `stats = {"seals_ok": 1, "seals_failed": 0, "last_seal_ok": false}` while
`store.all_receipts() == []` and the method returned `"no receipt produced"`. The counter is
incremented before the receipt is checked (`proxy.py:244-249`), so the operator-facing metric
overstates sealing.
*evidence*: `F24`, control `C-seal-ok`.

### F25 — a client that disconnects mid-stream leaves no record at all **H**
*input*: a streamed relay where the client socket breaks after the first SSE chunk was written
(`_write_chunk` raises `BrokenPipeError`, `proxy.py:580-584`).
*expected*: either a receipt for what was delivered, or a recorded refusal, and a terminated response.
*observed*: `rows: []`, `refusals: []`, `finished: false`, `stats: seals_ok 0 / seals_failed 0`,
exception `BrokenPipeError` propagating out of `_relay_stream`. One text fragment reached the client
and the ledger shows that the exchange never happened.
*evidence*: `F25` (3 processes), control `C-stream-whole` → 1 receipt, `finished: true`.

---

## Withdrawn, downgraded, and what we did **not** find

* **F26** — *withdrawn*. Our duplicate-`action_id` probe through `link_actions` never had a model
  proposal in the session, so the duplicate and the control produced identical output; the question
  was re-measured through `check_ledger` as **F28**, which has a working contrast.
* **F27** — *downgraded to an interoperability note*. A 9-digit fractional timestamp
  (`…T03:44:36.413806676Z`) is written by the journal and parses fine with `fromisoformat` on the
  declared floor (`Requires-Python: >=3.12`); only `strptime('%f')` fails. Not a defect on the
  supported Python.
* **`health.main` exit code** — checked and correct: it returns `1` when the ledger is unhealthy
  (`health.py:140-165`). No finding.
* **Our own instrument errors**, listed so the record is complete: `C-strand-unique` failed because
  our expectation assumed a link that no proposal supported, and round-2 `F15` was first measured
  without passing `source_prompt`, which cannot exercise an echo detector; both were re-done in
  round 3 with the corrected harness (`evidence/round3/probe_round3.py`).

Not tested: concurrent writers to one SQLite ledger; the native Cedar authorizer inside the
`cedar_python` wheel; the packaged CLI and the widget/FastAPI surface end to end; behaviour against
a live upstream model or a live deployment; SSE back-pressure and partial-write semantics beyond a
single forced failure; Linux and non-Windows paths; drift scoring internals; the `research` extra;
cryptographic review of the chain or Merkle construction. Absence of a finding above is not evidence
of correctness in those areas.
