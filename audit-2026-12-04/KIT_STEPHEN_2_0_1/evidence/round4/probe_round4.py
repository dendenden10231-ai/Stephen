"""Fourth round: two cases whose expectations were mis-encoded in round three.

Round 3 recorded F25 with the defective outcome as its expectation, and its
duplicate-action_id probe measured the model-proposal strand instead of the
intent/outcome pairing, so neither case distinguished the two inputs. Measured
here with the right instrument: an interrupted streamed relay, and one outcome
resolving two intents that share an action_id.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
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
    os.environ.update(HOME=str(home), USERPROFILE=str(home), SYSTEMROOT='C:\\Windows')
    os.chdir(out)
    sys.dont_write_bytecode = True
    blocked = []
    allowed = [ROOT, OLD, Path(sys.base_prefix).resolve()]

    def guard(event, values):
        if (event.startswith('socket.') and event != 'socket.__new__') or event in (
                'subprocess.Popen', 'os.system', 'os.spawn', 'os.exec'):
            blocked.append(event)
            raise RuntimeError('Network and child processes forbidden in local audit')
        if event == 'open' and isinstance(values[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(values[0])).resolve()
            flags = values[2] or 0
            write = any(c in (values[1] or '') for c in 'wax+') or bool(
                flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if path.name == '.env' or not any(path.is_relative_to(p) for p in allowed) or (
                    write and not path.is_relative_to(out)):
                blocked.append('open:' + str(path))
                raise RuntimeError('File access outside reviewed audit scope')

    sys.addaudithook(guard)
    from helix_adapter import HelixSession
    from helix_adapter.store import InMemoryReceiptStore
    from helix_adapter.journal import SessionJournal, INFERENCE_RECEIPT, ACTION_INTENT, ACTION_OUTCOME
    from helix_adapter.health import check_ledger
    from helix_adapter.proxy import _Proxy

    cases = []
    errors = []

    def record(ident, finding, expected, actual, details=None):
        cases.append({'id': ident, 'finding': finding, 'expected': expected, 'actual': actual,
                      'meets_expectation': actual == expected, 'details': details or {}})

    def body(sid, eid, **fields):
        return dict(session_id=sid, exchange_id=eid, turn=0,
                    timestamp='2026-12-04T00:00:00.000000000Z', canonical_version='1.0', **fields)

    class HarnessProxy(_Proxy):
        def __init__(self, label, break_after):
            self.buffer = bytearray()
            self.refusals = []
            self.statuses = []
            self.finished = False
            self.break_after = break_after
            self.writes = 0
            self.store = InMemoryReceiptStore()
            session = HelixSession(model_fn=None, store=self.store, session_id=label)
            self.server = type('Server', (), {'config': {
                'upstream': 'https://example.invalid/v1', 'timeout': 1, 'model': 'fixture',
                'session_obj': session,
                'stats': {'seals_ok': 0, 'seals_failed': 0, 'last_seal_ok': None,
                          'last_seal_ts': None, 'last_error': None}}})()

        def send_response(self, status):
            self.statuses.append(status)

        def send_header(self, key, value):
            pass

        def end_headers(self):
            pass

        def _write_chunk(self, data):
            self.writes += 1
            if self.writes > self.break_after:
                raise BrokenPipeError('synthetic client disconnect')
            self.buffer.extend(data)

        def _finish_chunked(self):
            self.finished = True

        def _refuse_unparseable(self, payload, reason, **kwargs):
            self.refusals.append(reason)

    def interrupted_stream():
        chunks = [b'data: ' + json.dumps({'choices': [{'index': 0, 'delta': {'content':
                    '[FACT] First part of a synthetic reply.'}}]}).encode() + b'\n\n',
                  b'data: ' + json.dumps({'choices': [{'index': 0, 'delta': {'content':
                    ' second part.'}}]}).encode() + b'\n\n',
                  b'data: [DONE]\n\n']

        class Resp:
            status = 200

            def __init__(self, lines):
                self._lines = list(lines)

            def readline(self):
                return self._lines.pop(0) if self._lines else b''

            def close(self):
                pass

        for label, break_after, expected_rows, finding in [
                ('F25b', 1, [0, 1], 'F25'), ('C-stream-whole', 99, [1, 0], None)]:
            proxy = HarnessProxy(label, break_after)
            raised = None
            try:
                proxy._relay_stream(Resp(list(chunks)),
                                    {'messages': [{'role': 'user', 'content': 'Fixture'}],
                                     'stream': True}, 'text/event-stream')
            except BaseException as exc:
                raised = type(exc).__name__
            kinds = [r.get('leaf_type') for r in proxy.store.all_receipts()]
            record(finding or 'C-stream-whole', finding, expected_rows,
                   [len(proxy.store.all_receipts()), len(proxy.refusals)],
                   {'exception': raised, 'leaf_types': kinds, 'writes': proxy.writes,
                    'finished': proxy.finished,
                    'stats': dict(proxy.server.config['stats']),
                    'relayed': bytes(proxy.buffer).decode('utf-8', 'replace')[:220]})

    def shared_action_id():
        for label, ids, finding in [('dup', ['shared', 'shared'], 'F28'),
                                    ('distinct', ['a1', 'a2'], None)]:
            store = InMemoryReceiptStore()
            journal = SessionJournal(store, label)
            journal.seal(body(label, 'proposal',
                              tool_calls=[{'name': 'noop', 'arguments': {'n': 7}}]),
                         INFERENCE_RECEIPT)
            for action_id in ids:
                journal.seal(body(label, 'intent-' + action_id, kind='action',
                                  action_id=action_id, phase='intent',
                                  action={'name': 'noop'}, verdict='proposed',
                                  tool_calls=None), ACTION_INTENT)
            journal.seal(body(label, 'outcome', kind='action', action_id=ids[0],
                              phase='outcome', action={'name': 'noop'}, verdict='executed',
                              tool_calls=None), ACTION_OUTCOME)
            report = check_ledger(store)
            intents = [r for r in store.get_session(label) if r.get('leaf_type') == ACTION_INTENT]
            outcomes = {r.get('action_id') for r in store.get_session(label)
                        if r.get('leaf_type') == ACTION_OUTCOME}
            unresolved = len([r for r in intents if r.get('action_id') not in outcomes])
            record((finding or 'C-orphan-pair') + '-' + label, finding, 1, unresolved,
                   {'action_ids': ids, 'health_healthy': report['healthy'],
                    'health_unresolved': report['unresolved'], 'rows': len(store.get_session(label))})

    for probe in [interrupted_stream, shared_action_id]:
        try:
            probe()
        except BaseException as exc:
            errors.append({'probe': probe.__name__, 'type': type(exc).__name__,
                           'message': str(exc)[:400]})

    failures = [c['id'] for c in cases if c['finding'] and not c['meets_expectation']]
    payload = {'utc': datetime.now(timezone.utc).isoformat(), 'python': sys.version,
               'version': importlib.metadata.version('helix-adapter'),
               'harness_sha256': digest(Path(__file__).resolve()),
               'package_sha256': {name: digest(OLD / 'wheel' / 'helix_adapter' / name)
                                  for name in ['proxy.py', 'health.py', 'strand.py', 'journal.py']},
               'cases': cases, 'unexpected_errors': errors, 'blocked_operations': blocked,
               'isolation': ('Cleared environment; synthetic HOME; Python audit hook, not an OS '
                             'sandbox; no external models; files only under the run directory.')}
    (out / 'results.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                                                default=str), encoding='utf-8')
    print(json.dumps({'cases': len(cases), 'failures': failures,
                      'errors': [e['probe'] for e in errors], 'blocked': blocked}, indent=2))


if __name__ == '__main__':
    main()
