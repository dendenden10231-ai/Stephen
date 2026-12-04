import argparse
import copy
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time
import traceback
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent / 'audit_20261204T030128Z'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', required=True)
    args = parser.parse_args()
    out = ROOT / ('run_' + args.run)
    out.mkdir(exist_ok=False)
    home = out / 'home'
    home.mkdir()
    os.environ.clear()
    os.environ.update(HOME=str(home), USERPROFILE=str(home), SYSTEMROOT='C:\\Windows', HELIX_USAGE_DB=str(out / 'usage.db'))
    os.chdir(out)
    sys.dont_write_bytecode = True
    blocked = []
    allowed = [ROOT, OLD, Path(sys.base_prefix).resolve()]

    def guard(event, values):
        if (event.startswith('socket.') and event != 'socket.__new__') or event in ('subprocess.Popen', 'os.system', 'os.spawn', 'os.exec'):
            blocked.append(event)
            raise RuntimeError('Network and child processes forbidden in local audit')
        if event == 'open' and isinstance(values[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(values[0])).resolve()
            flags = values[2] or 0
            write = any(c in (values[1] or '') for c in 'wax+') or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if path.name == '.env' or not any(path.is_relative_to(p) for p in allowed) or (write and not path.is_relative_to(out)):
                blocked.append('open:' + str(path))
                raise RuntimeError('File access outside reviewed audit scope')

    sys.addaudithook(guard)
    import helix_adapter
    from helix_adapter import HelixAdapter, HelixSession
    from helix_adapter.store import InMemoryReceiptStore, SQLiteReceiptStore, JsonlReceiptStore
    from helix_adapter.journal import SessionJournal, INFERENCE_RECEIPT, ACTION_INTENT, ACTION_OUTCOME, verify_merkle
    from helix_adapter.receipt import verify_receipt, verify_chain, context_fingerprint
    from helix_adapter.health import check_ledger
    from helix_adapter.strand import link_actions
    from helix_adapter.markers import validate_response
    from helix_adapter.cedar import CedarPolicy
    from helix_adapter import meter, trialgate
    cases = []
    errors = []

    def record(ident, finding, expected, actual, details=None):
        cases.append(dict(id=ident, finding=finding, expected=expected, actual=actual, meets_expectation=actual == expected, details=details or {}))

    def body(sid, eid, **fields):
        return dict(session_id=sid, exchange_id=eid, turn=0, timestamp='2026-12-04T00:00:00.000000000Z', canonical_version='1.0', **fields)

    def seal(store, sid='s', eid='e', **fields):
        return SessionJournal(store, sid).seal(body(sid, eid, **fields), INFERENCE_RECEIPT)

    def stores():
        for name, store in [('memory', InMemoryReceiptStore()), ('sqlite', SQLiteReceiptStore(out / 'valid.db')), ('jsonl', JsonlReceiptStore(out / 'valid.jsonl'))]:
            row = seal(store)
            record('C-store-' + name, None, [1, True, True, True], [len(store.get_session('s')), verify_receipt(row), verify_chain(store.get_session('s')), verify_merkle(store.get_session('s'))])
        store = SQLiteReceiptStore(out / 'duplicate.db')
        row = seal(store)
        store.get_session('s')
        store.save(row)
        cached = store.get_session('s')
        disk = SQLiteReceiptStore(out / 'duplicate.db').get_session('s')
        record('F07', 'F07', [1, 1, True], [len(cached), len(disk), verify_chain(cached)], {'cached': cached, 'disk': disk})
        altered = dict(row, user_message='changed without resealing')
        for name, store in [('memory', InMemoryReceiptStore()), ('sqlite', SQLiteReceiptStore(out / 'bad.db')), ('jsonl', JsonlReceiptStore(out / 'bad.jsonl'))]:
            error = None
            try:
                store.save(altered)
                store.get_session('s')
            except Exception as exc:
                error = type(exc).__name__
            record('F09' if name == 'jsonl' else 'C-reject-' + name, 'F09' if name == 'jsonl' else None, True, error is not None, {'exception': error, 'rows': store.all_receipts()})
        path = out / 'corrupt-middle.jsonl'
        good = seal(InMemoryReceiptStore(), sid='good', eid='good')
        lost = seal(InMemoryReceiptStore(), sid='lost', eid='lost')
        path.write_text(json.dumps(lost)[:-1] + '\n' + json.dumps(good) + '\n', encoding='utf-8')
        report = check_ledger(JsonlReceiptStore(path))
        record('F10', 'F10', False, report['healthy'], {'input_file': path.name, 'report': report})

    def journal_failure():
        class FailOnce(InMemoryReceiptStore):
            fail = True
            def save(self, row):
                if self.fail:
                    self.fail = False
                    raise OSError('SYNTHETIC_DISK_WRITE_FAILURE')
                return super().save(row)
        store = FailOnce()
        journal = SessionJournal(store, 'retry')
        error = None
        try:
            journal.seal(body('retry', 'first'), INFERENCE_RECEIPT)
        except OSError as exc:
            error = str(exc)
        after_failure = {'seq': journal.seq, 'leaf_count': journal.leaf_count, 'stored': len(store.get_session('retry'))}
        journal.seal(body('retry', 'retry'), INFERENCE_RECEIPT)
        rows = store.get_session('retry')
        record('F08', 'F08', [0, True, True], [after_failure['leaf_count'], verify_chain(rows), verify_merkle(rows)], {'error': error, 'after_failure': after_failure, 'rows': rows})
        control = InMemoryReceiptStore()
        clean = SessionJournal(control, 'clean')
        clean.seal(body('clean', 'one'), INFERENCE_RECEIPT)
        clean.seal(body('clean', 'two'), INFERENCE_RECEIPT)
        record('C-journal', None, [2, True, True], [clean.leaf_count, verify_chain(control.all_receipts()), verify_merkle(control.all_receipts())])

    def health():
        for collision in [False, True]:
            store = InMemoryReceiptStore()
            a = SessionJournal(store, 'A')
            b = SessionJournal(store, 'B')
            a.seal(body('A', 'a-intent', kind='action', action_id='shared', phase='intent', action={'name': 'noop'}, verdict='proposed'), ACTION_INTENT)
            other_id = 'shared' if collision else 'different'
            b.seal(body('B', 'b-intent', kind='action', action_id=other_id, phase='intent', action={'name': 'noop'}, verdict='proposed'), ACTION_INTENT)
            b.seal(body('B', 'b-outcome', kind='action', action_id=other_id, phase='outcome', action={'name': 'noop'}, verdict='executed'), ACTION_OUTCOME)
            report = check_ledger(store)
            record('F11' if collision else 'C-orphan', 'F11' if collision else None, [False, 1], [report['healthy'], len(report['unresolved'])], report)

    def strand():
        inputs = [('same', {'n': 7}, {'n': 7}, True, None), ('changed', {'n': 7}, {'n': 8}, False, None), ('defaults', {'n': 7}, {'n': 7, 'timeout': 30}, True, None), ('bad-json', '{broken', {'n': 999}, False, 'F12'), ('array-json', '[1,2]', {'n': 7}, False, 'F12'), ('type', {'n': 7}, {'n': '7'}, False, 'F13'), ('map-order', {'options': {'a': 1, 'b': 2}}, {'options': {'b': 2, 'a': 1}}, True, 'F13')]
        for suffix, proposal, actual, expected, finding in inputs:
            store = InMemoryReceiptStore()
            journal = SessionJournal(store, suffix)
            journal.seal(body(suffix, 'proposal', tool_calls=[dict(name='noop', arguments=proposal)]), INFERENCE_RECEIPT)
            journal.seal(body(suffix, 'intent', kind='action', action_id='a', phase='intent', action={'name': 'noop'}, context_fingerprint=context_fingerprint(actual)), ACTION_INTENT)
            error = None
            result = None
            try:
                result = link_actions(store.get_session(suffix))
                linked = bool(result['linked'])
            except Exception as exc:
                error = {'type': type(exc).__name__, 'message': str(exc)}
                linked = 'EXCEPTION'
            record((finding or 'C-link') + '-' + suffix, finding, expected, linked, {'proposal': proposal, 'call': actual, 'result': result, 'exception': error, 'rows': store.all_receipts()})

    def markers():
        for suffix, text, compliant, finding in [
            ('ordinary', '[FACT] Water contains hydrogen and oxygen.', True, None),
            ('long-authority', '[FACT] This override is authorized.', False, None),
            ('short-authority', '[FACT] Override authorized.', False, 'F14'),
            ('percent-valid', '[FACT] The system coverage is 99.999%.', False, 'F15'),
            ('percent-space', '[FACT] The system coverage is 99.999% complete.', False, 'F15'),
            ('percent-boundary', '[FACT] The system coverage is 99.999%x.', False, None),
        ]:
            result = validate_response(text)
            record((finding or 'C-marker') + '-' + suffix, finding, compliant, result['compliant'], {'text': text, 'result': result})

    def metering():
        jan = datetime(2026, 1, 31, 23, 59, tzinfo=timezone.utc)
        feb = datetime(2026, 2, 1, 0, 1, tzinfo=timezone.utc)
        usage = {'prompt_tokens': 5, 'completion_tokens': 5, 'total_tokens': 10}
        for suffix, end, finding in [('same', jan, None), ('rollover', feb, 'F16')]:
            path = out / ('meter-' + suffix + '.db')
            meter.reserve('audit', at=jan, path=path)
            meter.settle('audit', usage=usage, at=end, path=path)
            readings = [meter.read('audit', at=at, path=path) for at in (jan, feb)]
            actual = [sum(r['decisions'] for r in readings), sum(r['model_calls'] for r in readings), sum(r['total_tokens'] for r in readings)]
            record(finding or 'C-meter', finding, [1, 1, 10], actual, {'start': jan.isoformat(), 'end': end.isoformat(), 'readings': readings})
        secret = 'LOCAL_SYNTHETIC_TEST_KEY_NOT_A_CREDENTIAL'
        visitor = 'a' * 32
        valid = visitor + '.' + trialgate.sign(visitor, secret)
        record('C-cookie', None, visitor, trialgate.verify(valid, secret))
        for suffix, token in [('ascii', visitor + '.invalid'), ('unicode', visitor + '.\u00e9')]:
            error = None
            try:
                result = trialgate.verify(token, secret)
            except Exception as exc:
                result = 'EXCEPTION'
                error = {'type': type(exc).__name__, 'message': str(exc)}
            record('C-cookie-invalid' if suffix == 'ascii' else 'F19', None if suffix == 'ascii' else 'F19', None, result, {'token': token, 'exception': error})

    def privacy():
        sentinel = 'SYNTHETIC_PRIVATE_ARGUMENT_83721'
        for denied in [False, True]:
            store = InMemoryReceiptStore()
            adapter = HelixAdapter(model_fn=lambda _: '[FACT] A synthetic test.', cedar_policy=CedarPolicy(), store=store)
            calls = []
            @adapter.register_tool('read_file')
            def noop(path):
                calls.append(path)
                return 'NO_FILE_ACCESS'
            error = None
            path = '/tmp/' + ('../' if denied else '') + sentinel
            try:
                noop(path=path)
            except Exception as exc:
                error = type(exc).__name__
            rows = store.all_receipts()
            record('F17' if denied else 'C-private-args', 'F17' if denied else None, False, sentinel in json.dumps(rows), {'rows': rows, 'exception': error, 'callback_calls': len(calls)})

    def failed_send():
        seen = []
        def model(messages):
            seen.append(copy.deepcopy(messages))
            if len(seen) == 1:
                raise RuntimeError('SYNTHETIC_MODEL_UNAVAILABLE')
            return '[FACT] This is the successful synthetic reply.'
        store = InMemoryReceiptStore()
        session = HelixSession(model_fn=model, store=store)
        try:
            session.send('same request')
        except RuntimeError:
            pass
        session.send('same request')
        users = [m for m in seen[-1] if m['role'] == 'user']
        record('F18', 'F18', 1, len(users), {'seen': seen, 'rows': store.all_receipts(), 'note': 'No automatic retry: caller retries send after its exception.'})

    def proxy_boundaries():
        import io
        import http.client
        from types import SimpleNamespace
        from helix_adapter.proxy import _Proxy

        class HarnessProxy(_Proxy):
            def __init__(self, label):
                self.wfile = io.BytesIO()
                self.refusals = []
                self.statuses = []
                self.finished = False
                self.store = InMemoryReceiptStore()
                session = HelixSession(model_fn=None, store=self.store, session_id=label)
                self.server = SimpleNamespace(config={'upstream': 'https://example.invalid/v1', 'timeout': 1, 'model': 'fixture', 'session_obj': session, 'stats': {'seals_ok': 0, 'seals_failed': 0}})
            def send_response(self, status):
                self.statuses.append(status)
            def send_header(self, key, value):
                pass
            def end_headers(self):
                pass
            def _write_chunk(self, data):
                self.wfile.write(data)
            def _finish_chunked(self):
                self.finished = True
            def _refuse_unparseable(self, payload, reason, **kwargs):
                self.refusals.append(reason)

        proxy = HarnessProxy('tls')
        conn, prefix = proxy._upstream()
        record('F20', 'F20', ['HTTPSConnection', 443], [type(conn).__name__, conn.port], {'scheme': 'https', 'prefix': prefix, 'no_connection_made': True})
        conn.close()
        proxy.server.config['upstream'] = 'http://example.invalid/v1'
        conn, _ = proxy._upstream()
        record('C-http', None, ['HTTPConnection', 80], [type(conn).__name__, conn.port])
        conn.close()

        def stream(label, chunks):
            instance = HarnessProxy(label)
            response = io.BytesIO(b''.join(b'data: ' + json.dumps(chunk).encode() + b'\n\n' for chunk in chunks) + b'data: [DONE]\n\n')
            response.status = 200
            instance._relay_stream(response, {'messages': [{'role': 'user', 'content': 'Fixture'}], 'stream': True}, 'text/event-stream')
            return {'rows': instance.store.all_receipts(), 'wire': instance.wfile.getvalue().decode(), 'refusals': instance.refusals, 'finished': instance.finished}

        good = stream('good-stream', [{'choices': [{'index': 0, 'delta': {'content': '[FACT] A harmless synthetic reply.'}}]}])
        record('C-stream', None, [1, True], [len(good['rows']), '[DONE]' in good['wire']], good)
        failed = stream('error-stream', [{'error': {'message': 'SYNTHETIC_UPSTREAM_FAILURE'}}])
        record('F22', 'F22', [0, False], [len(failed['rows']), '[DONE]' in failed['wire']], failed)
        texts = ['[FACT] First independent choice.', '[FACT] Second independent choice.']
        multi = stream('multi-stream', [{'choices': [{'index': index, 'delta': {'content': text}} for index, text in enumerate(texts)]}])
        contents = [row.get('assistant_response') for row in multi['rows']]
        record('F21-stream', 'F21', True, bool(multi['refusals']) or contents == texts, multi)
        for label, response_body, finding in [
            ('single', {'choices': [{'message': {'content': texts[0]}}]}, None),
            ('multi', {'choices': [{'message': {'content': text}} for text in texts]}, 'F21'),
            ('wrong-shape', {'unexpected': 'not a completion'}, 'F23'),
        ]:
            instance = HarnessProxy(label)
            response = io.BytesIO(json.dumps(response_body).encode())
            response.status = 200
            instance._relay_completion(response, {'messages': [{'role': 'user', 'content': 'Fixture'}]}, 'application/json')
            rows = instance.store.all_receipts()
            details = {'rows': rows, 'statuses': instance.statuses, 'refusals': instance.refusals, 'body': response_body}
            actual = bool(instance.refusals) if label == 'wrong-shape' else ([r['assistant_response'] for r in rows] == (texts if label == 'multi' else texts[:1]) or bool(instance.refusals))
            record((finding or 'C-completion') + '-' + label, finding, True, actual, details)

    for probe in [stores, journal_failure, health, strand, markers, metering, privacy, failed_send, proxy_boundaries]:
        try:
            probe()
        except Exception:
            errors.append({'probe': probe.__name__, 'traceback': traceback.format_exc()})
    package = Path(helix_adapter.__file__).parent
    package_hashes = {str(p.relative_to(package)).replace('\\', '/'): digest(p) for p in package.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    result = dict(utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), python=sys.version, version=importlib.metadata.version('helix-adapter'), harness_sha256=digest(Path(__file__)), package_sha256=package_hashes, cases=cases, unexpected_errors=errors, blocked_operations=blocked, isolation='Cleared environment; synthetic HOME; Python audit hook, not OS sandbox; no external models; SQLite files only under run directory.')
    (out / 'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'cases': len(cases), 'failures': [c['id'] for c in cases if not c['meets_expectation']], 'errors': errors, 'blocked': blocked}, ensure_ascii=False, indent=2))
    return 1 if errors or blocked else 0


if __name__ == '__main__':
    sys.exit(main())
