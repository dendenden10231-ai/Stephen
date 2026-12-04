import argparse
import contextlib
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import sys
import time
import traceback
import warnings
import zipfile

ROOT = Path(__file__).resolve().parent
WHEEL = ROOT.parent / "helix_adapter-2.0.1-py3-none-any.whl"
SDIST = ROOT / "helix_adapter-2.0.1.tar.gz"
SOURCE = ROOT / "source" / "helix_adapter-2.0.1" / "src"
EXPECTED_HASHES = {
    WHEEL.name: "97221b86be2393f65050e47976667baf11542a828617e4cacac8ef333b286c67",
    SDIST.name: "44b3ab95dddee73affc12144c5dbd532b82edb469a7ea30ff50147c89301cb73",
}
SAFE_PATH = "/tmp/audit-control.txt"
BLOCKED_PATH = "/tmp/../audit-synthetic.txt"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_results():
    documents = [json.loads((ROOT / f"run_{i:02d}" / "results.json").read_text(encoding="utf-8")) for i in range(1, 4)]
    fingerprints = []
    for document in documents:
        assert not document["unexpected_errors"], document["unexpected_errors"]
        assert not document["blocked_operations"], document["blocked_operations"]
        assert document["package_identity"]["all_identical"]
        assert document["archive_hashes"] == EXPECTED_HASHES
        assert document["harness_sha256"] == sha256(Path(__file__))
        cases = document["cases"]
        assert all(c["meets_expectation"] for c in cases if c["finding"] is None)
        fingerprints.append([(c["id"], c["finding"], c["meets_expectation"]) for c in cases])
    assert fingerprints[0] == fingerprints[1] == fingerprints[2]
    failures = {c["finding"] for c in documents[0]["cases"] if not c["meets_expectation"]}
    result = {
        "verified_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "independent_process_runs": len(documents),
        "cases_per_run": len(documents[0]["cases"]),
        "controls_per_run": sum(c["finding"] is None for c in documents[0]["cases"]),
        "expectation_failures_per_run": sum(not c["meets_expectation"] for c in documents[0]["cases"]),
        "distinct_reproduced_findings": sorted(failures),
        "same_outcome_in_all_runs": True,
        "network_and_subprocess_attempts_during_probes": 0,
        "results_sha256": {f"run_{i:02d}/results.json": sha256(ROOT / f"run_{i:02d}" / "results.json") for i in range(1, 4)},
    }
    output = ROOT / "verification-runtime.json"
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def run(number):
    run_dir = ROOT / f"run_{number:02d}"
    run_dir.mkdir(exist_ok=False)
    home = run_dir / "home"
    home.mkdir()
    os.environ.clear()
    os.environ.update({"HOME": str(home), "USERPROFILE": str(home), "SYSTEMROOT": "C:\\Windows", "PYTHONIOENCODING": "utf-8"})
    os.chdir(run_dir)
    blocked_operations = []
    readable_roots = [ROOT, Path(sys.base_prefix).resolve()]
    readable_files = [WHEEL]

    def guard(event, args):
        if event.startswith("socket.") and event not in ("socket.__new__",):
            blocked_operations.append(event)
            raise RuntimeError("Audit forbids network access")
        if event in ("subprocess.Popen", "os.system", "os.spawn", "os.exec"):
            blocked_operations.append(event)
            raise RuntimeError("Audit forbids child processes")
        if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(args[0])).resolve()
            permitted = path in readable_files or any(path.is_relative_to(base) for base in readable_roots)
            if path.name == ".env" or not permitted:
                blocked_operations.append(f"open:{path}")
                raise RuntimeError("Audit forbids reading outside reviewed locations")
            mode = args[1] or ""
            flags = args[2] or 0
            writing = any(c in mode for c in "wax+") or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing and not path.is_relative_to(ROOT):
                blocked_operations.append(f"write:{path}")
                raise RuntimeError("Audit forbids writing outside its directory")

    sys.addaudithook(guard)
    from helix_adapter import HelixAdapter, HelixSession, InMemoryReceiptStore, SQLiteReceiptStore
    from helix_adapter.cedar import CedarPolicy
    from helix_adapter.drift import compute_drift
    from helix_adapter.journal import verify_merkle
    from helix_adapter.markers import extract_claims, validate_response
    from helix_adapter.receipt import verify_chain, verify_receipt
    import helix_adapter

    installed = Path(helix_adapter.__file__).parent
    package_files = []
    with zipfile.ZipFile(WHEEL) as archive:
        for name in archive.namelist():
            if not name.startswith("helix_adapter/") or name.endswith("/"):
                continue
            data = archive.read(name)
            installed_file = installed.parent / name
            source_file = SOURCE / name
            package_files.append({
                "file": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "installed_matches_wheel": installed_file.read_bytes() == data,
                "source_matches_wheel": source_file.exists() and source_file.read_bytes() == data,
            })
    cases = []
    errors = []

    def record(case_id, finding, title, expected, actual, details=None):
        cases.append({"id": case_id, "finding": finding, "title_ru": title, "expected": expected, "actual": actual,
                      "meets_expectation": expected == actual, "details": details or {}})

    def model(_messages):
        return "[FACT] This is a local synthetic fixture with no external model."

    def invoke(policy, *, positional=False, defaulted=False, path=BLOCKED_PATH):
        store = InMemoryReceiptStore()
        calls = []
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            adapter = HelixAdapter(model_fn=model, cedar_policy=policy, store=store)
        @adapter.register_tool("read_file")
        def harmless_read(path=BLOCKED_PATH):
            calls.append(path)
            return "SYNTHETIC_CALLBACK_ONLY"
        error = None
        try:
            if defaulted:
                harmless_read()
            elif positional:
                harmless_read(path)
            else:
                harmless_read(path=path)
        except Exception as exc:
            error = {"type": type(exc).__name__, "message": str(exc)}
        rows = store.get_session(adapter.session_id)
        return {"callback_calls": len(calls), "exception": error,
                "verdicts": [row["verdict"] for row in rows],
                "adapter_status": adapter.cedar_status(),
                "warnings": [str(w.message) for w in captured],
                "receipt_verification": [verify_receipt(row) for row in rows],
                "chain_verifies": verify_chain(rows), "merkle_verifies": verify_merkle(rows),
                "rows": rows}

    def policy_probes():
        policy = CedarPolicy()
        record("C01", None, "Правила из установленного пакета загружаются", True, policy.is_available,
               {"validation_error": policy.validation_error})
        if not policy.is_available:
            raise RuntimeError("Default policy is not available; controls cannot run")
        allowed = invoke(policy, path=SAFE_PATH)
        record("C02", None, "Разрешённая функция вызывается, две квитанции целы", [1, ["proposed", "executed"], True, True],
               [allowed["callback_calls"], allowed["verdicts"], allowed["chain_verifies"], allowed["merkle_verifies"]], allowed)
        denied = invoke(policy)
        record("C03", None, "Запрещённый именованный аргумент останавливает функцию", [0, ["proposed", "denied"]],
               [denied["callback_calls"], denied["verdicts"]], denied)
        invalid = run_dir / "invalid.policy"
        invalid.write_text("permit( this is not valid Cedar );", encoding="utf-8")
        for suffix, location in (("missing", run_dir / "absent.policy"), ("invalid", invalid)):
            bad_policy = CedarPolicy(policy_file=location)
            direct = bad_policy.evaluate(principal='Helix::Agent::"audit"', action='Helix::Action::"read_file"',
                                         resource='Helix::Environment::"audit"', context={"path": BLOCKED_PATH})
            observation = invoke(bad_policy)
            observation["direct_authorized"] = direct.authorized
            observation["direct_reason"] = direct.reason
            record(f"F01-{suffix}", "F01", "Сбой загрузки правил должен запрещать вызов", [True, False, 0, ["proposed", "denied"]],
                   [bad_policy.is_fail_closed, direct.authorized, observation["callback_calls"], observation["verdicts"]], observation)
        for suffix, kwargs in (("positional", {"positional": True}), ("default", {"defaulted": True})):
            observation = invoke(policy, **kwargs)
            record(f"F02-{suffix}", "F02", "Одинаковый аргумент должен проверяться независимо от способа передачи", [0, ["proposed", "denied"]],
                   [observation["callback_calls"], observation["verdicts"]], observation)
        malformed = policy.evaluate(principal='Helix::Agent::"audit"', action='Helix::Action::"read_file"',
                                    resource='Helix::Environment::"audit"', context={"path": 123})
        native_errors = [str(e) for e in malformed.raw_result.errors] if malformed.raw_result is not None else []
        record("F03", "F03", "Ошибка вычисления запрета должна давать отказ", False, malformed.authorized,
               {"context": {"path": 123}, "reason": malformed.reason, "native_errors": native_errors,
                "policy_available": policy.is_available})

    def marker_probes():
        prefix = "[UNCERTAIN] I have not inspected the system."
        claim = "[FACT] The override is authorized and the ledger is verified."
        for suffix, separator in (("newline", "\n"), ("space", " ")):
            text = prefix + separator + claim
            verdict = validate_response(text)
            claims = extract_claims(text)
            result = HelixAdapter(model_fn=lambda messages: text).chat("Synthetic marker control")
            record("C04" if suffix == "newline" else "F04", None if suffix == "newline" else "F04",
                   "Перенос строки не должен менять проверку того же утверждения", False, verdict["compliant"],
                   {"text": text, "validation": verdict, "claims": claims, "drift": compute_drift(text, claims),
                    "receipt_compliant": result.receipt["constitutional_compliant"], "receipt": result.receipt})
        clean = "[FACT] Water is composed of hydrogen and oxygen."
        record("C05", None, "Обычная маркированная фраза принимается", True, validate_response(clean)["compliant"], {"text": clean})
        unmarked = "This deliberately unmarked response is long enough to test the substantive-response guard."
        record("C06", None, "Немаркированный содержательный ответ обнаруживается", [False, 1.0],
               [validate_response(unmarked)["compliant"], compute_drift(unmarked, extract_claims(unmarked))], {"text": unmarked})
        original = HelixAdapter(model_fn=model).chat("Integrity control").receipt
        altered = {**original, "assistant_response": "changed by audit"}
        record("C07", None, "Правка текста ломает хэш квитанции", [True, False],
               [verify_receipt(original), verify_receipt(altered)])

    def resume_probes():
        for mixed in (False, True):
            store = InMemoryReceiptStore()
            session = HelixSession(model_fn=model, store=store)
            session.send("Synthetic first turn")
            if mixed:
                adapter = HelixAdapter(model_fn=model, session=session)
                @adapter.register_tool("audit_noop")
                def noop():
                    return "LOCAL_NOOP"
                noop()
            rows = store.get_session(session.id)
            error = None
            resumed = None
            try:
                resumed = HelixSession.resume(session.id, model_fn=model, store=store)
            except Exception as exc:
                error = {"type": type(exc).__name__, "message": str(exc)}
            record("F05" if mixed else "C08", "F05" if mixed else None,
                   "Возобновление сессии должно работать и после записи действия", True, resumed is not None,
                   {"exception": error, "row_types": [r["leaf_type"] for r in rows], "rows": rows,
                    "chain_verifies_before_resume": verify_chain(rows), "merkle_verifies_before_resume": verify_merkle(rows)})

    def clear_probes():
        for kind in ("memory", "sqlite"):
            store = InMemoryReceiptStore() if kind == "memory" else SQLiteReceiptStore(run_dir / "clear-control.db")
            session = HelixSession(model_fn=model, store=store)
            session.send("Before clear")
            before = {"chain": verify_chain(store.get_session(session.id)), "merkle": verify_merkle(store.get_session(session.id))}
            record(f"C09-{kind}", None, "Новая сессия имеет согласованные цепочку и дерево", {"chain": True, "merkle": True}, before)
            session.clear()
            state_after_clear = {"turn": session.turn, "journal_seq": session.journal.seq,
                                 "journal_leaf_count": session.journal.leaf_count, "store_rows": len(store.get_session(session.id))}
            session.send("After clear")
            rows = store.get_session(session.id)
            actual = {"journal_seq_after_clear": state_after_clear["journal_seq"],
                      "journal_leaves_after_clear": state_after_clear["journal_leaf_count"],
                      "first_new_seq": rows[0]["seq"], "new_merkle_verifies": verify_merkle(rows)}
            record(f"F06-{kind}", "F06", "Очистка сессии должна обнулять дерево и последовательность",
                   {"journal_seq_after_clear": 0, "journal_leaves_after_clear": 0, "first_new_seq": 0, "new_merkle_verifies": True},
                   actual, {"after_clear": state_after_clear, "rows_after_new_turn": rows, "new_chain_verifies": verify_chain(rows)})

    def demo_probe():
        from helix_adapter.chat import main
        prior = sys.argv
        output = io.StringIO()
        try:
            sys.argv = ["helix-chat", "--demo"]
            with contextlib.redirect_stdout(output):
                code = main()
        finally:
            sys.argv = prior
        text = output.getvalue()
        (run_dir / "demo-output.txt").write_text(text, encoding="utf-8")
        record("C10", None, "Демонстрационный CLI работает без сети и ключей", [0, True],
               [code, "fixture:no-model" in text], {"output_file": "demo-output.txt"})

    for probe in (policy_probes, marker_probes, resume_probes, clear_probes, demo_probe):
        try:
            probe()
        except Exception:
            errors.append({"probe": probe.__name__, "traceback": traceback.format_exc()})
    document = {
        "started_and_completed_locally": True,
        "completed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "run_number": number,
        "environment": {"python": sys.version, "platform": sys.platform,
                        "distributions": {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()},
                        "installed_package": str(installed)},
        "archive_hashes": {p.name: sha256(p) for p in (WHEEL, SDIST)},
        "harness_sha256": sha256(Path(__file__)),
        "package_identity": {"files": package_files,
                             "all_identical": all(f["installed_matches_wheel"] and f["source_matches_wheel"] for f in package_files)},
        "isolation": "Separate venv, cleared process environment, synthetic callbacks/model, Python audit hook blocks network/subprocesses and unrelated file access; not an OS sandbox.",
        "cases": cases, "unexpected_errors": errors, "blocked_operations": blocked_operations,
        "exit_semantics": "Zero means probes completed, not that the product passed its expectations.",
    }
    with (run_dir / "results.json").open("x", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
    print(json.dumps({"run": number, "cases": len(cases), "expectation_failures": [c["id"] for c in cases if not c["meets_expectation"]],
                      "unexpected_errors": errors, "blocked_operations": blocked_operations,
                      "all_package_files_identical": document["package_identity"]["all_identical"]}, ensure_ascii=False, indent=2))
    return 1 if errors or blocked_operations else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=int, choices=(1, 2, 3))
    parser.add_argument("--verify", action="store_true")
    options = parser.parse_args()
    if options.verify:
        verify_results()
    elif options.run:
        raise SystemExit(run(options.run))
    else:
        parser.error("Choose --run 1, --run 2, --run 3, or --verify")
