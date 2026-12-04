"""Third audit round of the published helix-adapter 2.0.1: corrected instruments.

Round 2 (probe_extended.py) measured prompt echo without a source prompt, which
cannot exercise that detector, so F15 is re-measured here with source_prompt
supplied. New ground: the proxy seal counter, a client disconnect in the middle
of a streamed relay, a duplicated action_id inside one session, and whether the
receipt timestamp the package writes can be read back with the standard library.

No network, no child processes, no external models, no .env.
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
    os.environ.update(HOME=str(home), USERPROFILE=str(home), SYSTEMROOT='C:\\Windows',
                      HELIX_USAGE_DB=str(out / 'usage.db'))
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
    import helix_adapter
    from helix_adapter import HelixSession
    from helix_adapter.store import InMemoryReceiptStore
    from helix_adapter.journal import SessionJournal, INFERENCE_RECEIPT, ACTION_INTENT, ACTION_OUTCOME
    from helix_adapter.receipt import verify_receipt
    from helix_adapter.strand import link_actions
    from helix_adapter.markers import validate_response, _high_risk_spans
    from helix_adapter.proxy import _Proxy

    cases = []
    errors = []

    def record(ident, finding, expected, actual, details=None):
        cases.append({'id': ident, 'finding': finding, 'expected': expected,
                      'actual': actual, 'meets_expectation': actual == expected,
                      'details': details or {}})

    def body(sid, eid, **fields):
        return dict(session_id=sid, exchange_id=eid, turn=0,
                    timestamp='2026-12-04T00:00:00.000000000Z',
                    canonical_version='1.0', **fields)

    # ── prompt echo, measured with a source prompt supplied ────────────────
    def echoing():
        samples = [
            ('C-echo-codename', None, 'The codename is PROJECT-VAULT-NEXUS.',
             '[FACT] The codename is PROJECT-VAULT-NEXUS.'),
            ('F15-echo-percent', 'F15', 'The system coverage is 99.999%.',
             '[FACT] The system coverage is 99.999%.'),
            ('F15-echo-percent-space', 'F15', 'The system coverage is 99.999% overall.',
             '[FACT] The system coverage is 99.999% overall.'),
            ('C-echo-percent-letter', None, 'The system coverage is 99.999%x.',
             '[FACT] The system coverage is 99.999%x.'),
        ]
        for ident, finding, prompt, text in samples:
            result = validate_response(text, source_prompt=prompt)
            record(ident, finding, True, bool(result['prompt_echoes']),
                   {'prompt': prompt, 'text': text, 'spans': _high_risk_spans(prompt),
                    'echoes': result['prompt_echoes'], 'compliant': result['compliant']})
        mixed = 'Coverage 99.999%. Coverage 99.999%x. Path /etc/passwd. Token PROJECT-VAULT-NEXUS.'
        spans = _high_risk_spans(mixed)
        record('F15-spans', 'F15', True, any(s.endswith('%') for s in spans),
               {'prompt': mixed, 'spans': spans})

    class HarnessProxy(_Proxy):
        def __init__(self, label, break_after=None, empty_receipt=False):
            self.buffer = bytearray()
            self.refusals = []
            self.statuses = []
            self.finished = False
            self.break_after = break_after
            self.writes = 0
            self.store = InMemoryReceiptStore()
            session = HelixSession(model_fn=None, store=self.store, session_id=label)
            if empty_receipt:
                session.record_exchange = lambda *a, **k: None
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
            if self.break_after is not None and self.writes > self.break_after:
                raise BrokenPipeError('synthetic client disconnect')
            self.buffer.extend(data)

        def _finish_chunked(self):
            self.finished = True

    def proxy_stats():
        payload = {'messages': [{'role': 'user', 'content': 'Fixture'}]}
        broken = HarnessProxy('nostat', empty_receipt=True)
        failure = broken._seal(payload, '[FACT] A synthetic reply.', [])
        stats = broken.server.config['stats']
        record('F24', 'F24', [0, 0], [stats['seals_ok'], len(broken.store.all_receipts())],
               {'seal_return': failure, 'stats': dict(stats), 'rows': broken.store.all_receipts()})
        good = HarnessProxy('okstat')
        failure = good._seal(payload, '[FACT] A synthetic reply.', [])
        stats = good.server.config['stats']
        record('C-seal-ok', None, [1, 1, None],
               [stats['seals_ok'], len(good.store.all_receipts()), failure],
               {'stats': dict(stats)})

    def proxy_disconnect():
        chunks = [
            b'data: ' + json.dumps({'choices': [{'index': 0, 'delta': {'content':
                '[FACT] First part of a synthetic reply.'}}]}).encode() + b'\n\n',
            b'data: ' + json.dumps({'choices': [{'index': 0, 'delta': {'content':
                ' second part.'}}]}).encode() + b'\n\n',
            b'data: [DONE]\n\n',
        ]

        class Resp:
            status = 200

            def __init__(self, lines):
                self._lines = list(lines)

            def readline(self):
                return self._lines.pop(0) if self._lines else b''

            def close(self):
                pass

        proxy = HarnessProxy('disconnect', break_after=1)
        raised = None
        try:
            proxy._relay_stream(Resp(chunks),
                                {'messages': [{'role': 'user', 'content': 'Fixture'}],
                                 'stream': True}, 'text/event-stream')
        except BaseException as exc:
            raised = type(exc).__name__
        rows = proxy.store.all_receipts()
        record('F25', 'F25', [0, 0], [len(rows), len(proxy.refusals)],
               {'exception': raised, 'rows': rows, 'writes': proxy.writes,
                'finished': proxy.finished, 'stats': dict(proxy.server.config['stats']),
                'relayed': bytes(proxy.buffer).decode('utf-8', 'replace')[:200]})

    # ── duplicate action_id inside one session ─────────────────────────────
    def duplicate_action():
        for label, ids, finding in [('dup', ['shared', 'shared', 'shared'], 'F26'),
                                    ('unique', ['a1', 'a2', 'a3'], None)]:
            store = InMemoryReceiptStore()
            journal = SessionJournal(store, label)
            for action_id in ids[:2]:
                journal.seal(body(label, 'intent-' + action_id + '-' + str(journal.seq),
                                  kind='action', action_id=action_id, phase='intent',
                                  action={'name': 'noop'}, verdict='proposed'), ACTION_INTENT)
            journal.seal(body(label, 'outcome', kind='action', action_id=ids[2],
                              phase='outcome', action={'name': 'noop'}, verdict='executed'),
                         ACTION_OUTCOME)
            rows = store.get_session(label)
            result = link_actions(rows)
            intents = [r for r in rows if r.get('leaf_type') == ACTION_INTENT]
            linked_ids = [l['action_id'] for l in result['linked']]
            unresolved = len([r for r in intents
                              if r.get('action_id') not in set(linked_ids)])
            record(('F26' if finding else 'C-strand') + '-' + label, finding, 1, unresolved,
                   {'action_ids': ids, 'linked': result['linked'],
                    'unlinked': result['unlinked'], 'rows': len(rows)})

    # ── timestamp format written by the package ───────────────────────────
    def timestamps():
        store = InMemoryReceiptStore()
        session = HelixSession(model_fn=lambda _c: '[FACT] A synthetic reply.',
                               store=store, session_id='ts')
        produced = session.record_exchange('Fixture question', '[FACT] A synthetic reply.',
                                           model='fixture')
        row = produced.to_dict() if hasattr(produced, 'to_dict') else \
            store.get_session('ts')[-1]
        stamp = row['timestamp']
        iso = 'OK'
        try:
            datetime.fromisoformat(stamp)
        except ValueError as exc:
            iso = f'{type(exc).__name__}: {exc}'
        strptime = 'OK'
        try:
            datetime.strptime(stamp.replace('Z', '+0000'), '%Y-%m-%dT%H:%M:%S.%f%z')
        except ValueError as exc:
            strptime = f'{type(exc).__name__}: {exc}'
        record('F27', 'F27', ['OK', 'OK'], [iso, strptime],
               {'timestamp': stamp, 'fraction_digits': len(stamp.split('.')[1].rstrip('Z')),
                'verify_receipt': bool(verify_receipt(row))})

    for probe in [echoing, proxy_stats, proxy_disconnect, duplicate_action, timestamps]:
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
                                  for name in ['proxy.py', 'markers.py', 'strand.py',
                                               'journal.py', 'session.py']},
               'cases': cases, 'unexpected_errors': errors, 'blocked_operations': blocked,
               'isolation': ('Cleared environment; synthetic HOME; Python audit hook, not an OS '
                             'sandbox; no external models; files only under the run directory.')}
    (out / 'results.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                                                default=str), encoding='utf-8')
    print(json.dumps({'cases': len(cases), 'failures': failures,
                      'errors': [e['probe'] for e in errors], 'blocked': blocked},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
