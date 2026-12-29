"""Offline acceptance checks. Run with python3 scripts/test-session-contracts.py [binary]."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import unittest


BINARY = Path(sys.argv[1] if len(sys.argv) > 1 else './bloodpie').resolve()
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rpc_client import RpcClient, RpcError  # noqa: E402
# How far above a trivial call a tool may take the program's peak memory, whatever the size
# of the file it is given: the files in these checks are 200 MB to 1 GiB. A file read a block
# at a time adds well under a megabyte. grep with a context keeps the lines before a possible
# match, up to 16 MiB of them, which measures about 20 MB.
GROWTH = 16 << 20
CONTEXT_GROWTH = 48 << 20


class Contracts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()

    def invoke(self, *args, cwd=None, stdin='', check=True):
        cwd = cwd or self.home
        return subprocess.run(
            [BINARY, '--echo', *args], cwd=cwd, input=stdin,
            env={'HOME': str(self.home), 'PWD': str(cwd), 'PATH': '/usr/bin:/bin',
                 'PI_OFFLINE': '1', 'BLOODPIE_HTTP': '0'},
            timeout=15, capture_output=True, text=True, check=check)

    def client(self, *flags, on_dialog=None, cwd=None):
        """A live RPC session, for exchanges that depend on what came back."""
        cwd = cwd or self.home
        client = RpcClient(str(BINARY), ['--echo', *flags], on_dialog=on_dialog, cwd=str(cwd),
                           env={'HOME': str(self.home), 'PWD': str(cwd), 'PATH': '/usr/bin:/bin',
                                'PI_OFFLINE': '1', 'BLOODPIE_HTTP': '0'})
        client.start()
        self.addCleanup(client.stop)
        return client

    def measure(self, *args):
        """Runs the program to its end. Answers its output and its peak resident memory in bytes."""
        with tempfile.TemporaryFile() as out:
            proc = subprocess.Popen(
                [BINARY, '--echo', *args], cwd=self.home, stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.DEVNULL,
                env={'HOME': str(self.home), 'PWD': str(self.home), 'PATH': '/usr/bin:/bin',
                     'PI_OFFLINE': '1', 'BLOODPIE_HTTP': '0'})
            watchdog = threading.Timer(120, proc.kill)
            watchdog.start()
            try:
                _, status, usage = os.wait4(proc.pid, 0)
            finally:
                watchdog.cancel()
            proc.returncode = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status)
            self.assertEqual(proc.returncode, 0)
            out.seek(0)
            text = out.read().decode()
        # Linux reports kilobytes, macOS bytes.
        return text, usage.ru_maxrss * (1 if sys.platform == 'darwin' else 1024)

    def baseline(self):
        """The peak memory of a call that reads six bytes, measured the same way."""
        (self.home / 'small.txt').write_text('small\n')
        return self.measure('--no-session', '-p', 'tool:read small.txt')[1]

    def rpc(self, *commands, flags=()):
        stdin = ''.join(json.dumps(cmd) + '\n' for cmd in commands)
        result = self.invoke('--mode', 'rpc', *flags, stdin=stdin)
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        replies = [r for r in responses if r['type'] == 'response']
        self.assertEqual([r['command'] for r in replies], [c['type'] for c in commands])
        return replies

    def test_continue_is_scoped_to_workspace(self):
        first, second = self.home / 'a-b', self.home / 'a/b'
        first.mkdir()
        second.mkdir(parents=True)
        self.invoke('-p', 'first-workspace', cwd=first)
        original, = self.home.rglob('*.jsonl')
        snapshot = original.read_bytes()
        self.invoke('--continue', '-p', 'second-workspace', cwd=second)
        self.assertTrue(original.read_bytes() == snapshot, 'first session modified')
        self.assertEqual(len(list(self.home.rglob('*.jsonl'))), 2)

    def test_continue_filters_legacy_collisions(self):
        first, second = self.home / 'a-b', self.home / 'a/b'
        first.mkdir()
        second.mkdir(parents=True)
        self.invoke('-p', 'first', cwd=first)
        original, = self.home.rglob('*.jsonl')
        legacy = original.with_name('session.jsonl')
        original.rename(legacy)
        snapshot = legacy.read_bytes()
        self.invoke('--continue', '-p', 'other-workspace-marker', cwd=second)
        self.assertEqual(legacy.read_bytes(), snapshot)
        self.invoke('--resume', '-p', 'back-again', cwd=first)
        self.assertIn('back-again', legacy.read_text())
        self.assertNotIn('other-workspace-marker', legacy.read_text())

    def test_legacy_directory_checks_header_before_resume(self):
        # Old Bloodpie directories are keyed by the FNV hash of the workspace.
        key = 1469598103934665603
        for char in str(self.home):
            key = ((key ^ ord(char)) * 1099511628211) % (1 << 64)
        root = self.home / 'sessions'
        legacy = root / f'cwd-{key}' / 'session.jsonl'
        legacy.parent.mkdir(parents=True)
        self.invoke('--session', legacy, '-p', 'legacy-start')
        self.invoke('--session-dir', root, '--continue', '-p', 'legacy-resumed')
        self.assertIn('legacy-resumed', legacy.read_text())
        lines = legacy.read_text().splitlines()
        header = json.loads(lines[0])
        header['cwd'] = str(root)
        lines[0] = json.dumps(header)
        legacy.write_text('\n'.join(lines) + '\n')
        snapshot = legacy.read_bytes()
        self.invoke('--session-dir', root, '--continue', '-p', 'wrong-header')
        self.assertEqual(snapshot, legacy.read_bytes())

    def test_alias_cannot_resume_unrelated_workspace(self):
        first, second = self.home / 'a-b', self.home / 'other'
        first.mkdir()
        second.mkdir()
        alias = self.home / 'a/b'
        alias.parent.mkdir()
        alias.symlink_to(second, target_is_directory=True)
        self.invoke('-p', 'first', cwd=first)
        original, = self.home.rglob('*.jsonl')
        snapshot = original.read_bytes()
        self.invoke('--continue', '-p', 'via-alias', cwd=alias)
        self.assertEqual(original.read_bytes(), snapshot)

    def test_ephemeral_repl_ignores_existing_history(self):
        self.invoke('-p', 'saved')
        original, = self.home.rglob('*.jsonl')
        snapshot = original.read_bytes()
        control = self.invoke('--repl', stdin='/quit\n')
        self.assertIn('(resumed ', control.stdout)
        result = self.invoke('--repl', '--no-session', stdin='private\n/new\nmore\n/quit\n')
        self.assertNotIn('(resumed ', result.stdout)
        self.assertIn('more', result.stdout)
        self.assertEqual(list(self.home.rglob('*.jsonl')), [original])
        self.assertEqual(original.read_bytes(), snapshot)

    def test_repl_no_session(self):
        result = self.invoke('--repl', '--no-session', stdin='hello\n/quit\n')
        self.assertIn('hello', result.stdout)
        self.assertFalse(list(self.home.rglob('*.jsonl')))

    def test_rpc_clone_no_session(self):
        # As in Pi, a session that is not saved is cloned in memory: it works and writes nothing.
        reply, = self.rpc({'type': 'clone'}, flags=('--no-session',))
        self.assertTrue(reply['success'])
        self.assertEqual(reply['data'], {'cancelled': False})
        self.assertFalse(list(self.home.rglob('*.jsonl')))

    def test_clone_creates_distinct_snapshots(self):
        root = self.home / 'copies'
        replies = self.rpc({'type': 'prompt', 'message': 'before'},
                           {'type': 'clone'}, {'type': 'get_state'},
                           {'type': 'prompt', 'message': 'after-clone'},
                           {'type': 'clone'}, {'type': 'get_state'},
                           {'type': 'prompt', 'message': 'after-second'}, flags=('--session-dir', root))
        self.assertTrue(all(r['success'] for r in replies))
        first, second = replies[2]['data'], replies[5]['data']
        self.assertNotEqual(first['sessionId'], second['sessionId'])
        self.assertNotEqual(first['sessionFile'], second['sessionFile'])
        for state in (first, second):
            path = Path(state['sessionFile'])
            self.assertIn(root, path.parents)
            header = json.loads(path.read_text().splitlines()[0])
            self.assertEqual(header['id'], state['sessionId'])
            self.assertEqual(header['cwd'], str(self.home))
        self.assertEqual(header['parentSession'], first['sessionFile'])
        # As in Pi, the clone becomes the open session, so turns go to the newest one.
        earlier = Path(first['sessionFile']).read_text()
        later = Path(second['sessionFile']).read_text()
        self.assertIn('after-clone', earlier)
        self.assertNotIn('after-second', earlier)
        self.assertIn('after-clone', later)
        self.assertIn('after-second', later)

    def test_failed_clone_keeps_active_session(self):
        blocked = self.home / 'regular-file'
        blocked.touch()
        # As in Pi, a session without a conversation is cloned in memory and writes nothing,
        # so a prompt comes first: then the clone has something to save, and cannot.
        _, before, clone, after = self.rpc({'type': 'prompt', 'message': 'kept'}, {'type': 'get_state'}, {'type': 'clone'},
                                           {'type': 'get_state'}, flags=('--session-dir', blocked))
        self.assertFalse(clone['success'])
        self.assertIn('save', clone['error'])
        # The first state may be read while the prompt is still being answered, so
        # the comparison is of what a clone would change: which session this is.
        def identity(state):
            return {key: state['data'].get(key) for key in ('sessionFile', 'sessionId', 'sessionName')}
        self.assertEqual(identity(before), identity(after))
        self.assertEqual(after['data']['messageCount'], 2)
        self.assertFalse(list(self.home.rglob('*.jsonl')))

    def test_new_session_resets_identity(self):
        replies = self.rpc({'type': 'set_session_name', 'name': 'first'},
                           {'type': 'get_state'}, {'type': 'new_session'}, {'type': 'get_state'})
        self.assertTrue(all(r['success'] for r in replies))
        before, after = replies[1]['data'], replies[3]['data']
        self.assertEqual(before['sessionName'], 'first')
        self.assertFalse(after.get('sessionName'))
        self.assertNotEqual(before['sessionId'], after['sessionId'])

    def test_new_session_detaches_loaded_history(self):
        path = self.home / 'saved.jsonl'
        self.invoke('--session', path, '-p', 'previous')
        original = path.read_bytes()
        replies = self.rpc({'type': 'switch_session', 'sessionPath': str(path)},
                           {'type': 'get_state'}, {'type': 'new_session'}, {'type': 'get_state'})
        self.assertTrue(all(r['success'] for r in replies))
        old, new = replies[1]['data'], replies[3]['data']
        self.assertEqual(old['sessionFile'], str(path))
        self.assertGreater(old['messageCount'], 0)
        self.assertFalse(new.get('sessionFile'))
        self.assertEqual(new['messageCount'], 0)
        self.assertNotEqual(old['sessionId'], new['sessionId'])
        self.assertEqual(path.read_bytes(), original)

    def test_damaged_session_not_rewritten(self):
        path = self.home / 'chat.jsonl'
        self.invoke('--session', path, '-p', 'before')
        valid = path.read_bytes()
        header, rest = valid.split(b'\n', 1)
        for case, original in {
            'empty': b'',
            'truncated': valid + b'{bad\n',
            'middle': header + b'\n{bad\n' + rest,
            'unknown': valid + b'{"type":"unknown_future_record"}\n',
            'invalid_utf8': valid + b'\xff\n',
            'duplicate_header': valid + header + b'\n',
        }.items():
            with self.subTest(case=case):
                path.write_bytes(original)
                result = self.invoke('--session', path, '-p', 'after', check=False)
                self.assertEqual(path.read_bytes(), original)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('faux(faux-1)', result.stdout)

    def test_save_failure_exit_status(self):
        parent = self.home / 'regular-file'
        parent.touch()
        result = self.invoke('--session', parent / 'chat.jsonl', '-p', 'hi', check=False)
        self.assertNotEqual(result.returncode, 0, result.stderr)

    @unittest.skipIf(os.geteuid() == 0, 'root bypasses directory write permissions')
    def test_json_save_failure_after_turn(self):
        directory = self.home / 'locked'
        directory.mkdir(mode=0o500)
        self.addCleanup(directory.chmod, 0o700)
        result = self.invoke('--mode', 'json', '--session', directory / 'chat.jsonl',
                             '-p', 'finish-turn', check=False)
        self.assertNotEqual(result.returncode, 0)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        settled = [e for e in events if e['type'] == 'agent_settled']
        self.assertEqual(settled, [{'type': 'agent_settled', 'aborted': False}])
        # The failure is an event of its own, the same one RPC mode writes.
        failed = [e for e in events if e['type'] == 'session_save_failed']
        self.assertEqual(failed, [{'type': 'session_save_failed', 'sessionFile': str(directory / 'chat.jsonl')}])
        self.assertLess(events.index(failed[0]), events.index(settled[0]))
        self.assertFalse(list(directory.iterdir()))

    @unittest.skipIf(os.geteuid() == 0, 'root bypasses directory write permissions')
    def test_failed_save_is_reported_without_losing_the_reply(self):
        directory = self.home / 'locked'
        directory.mkdir(mode=0o500)
        self.addCleanup(directory.chmod, 0o700)
        printed = self.invoke('--session', directory / 'chat.jsonl', '-p', 'paid-for', check=False)
        self.assertNotEqual(printed.returncode, 0)
        self.assertIn('paid-for', printed.stdout)
        self.assertIn('could not save', printed.stderr)
        # An RPC client reads the protocol, not stderr.
        remote = self.invoke('--mode', 'rpc', '--session', directory / 'chat.jsonl',
                             stdin=json.dumps(dict(id='1', type='prompt', message='hello')) + '\n')
        events = [json.loads(line) for line in remote.stdout.splitlines()]
        self.assertIn('session_save_failed', [e['type'] for e in events])

    def test_literal_agent_dir_is_prompt_text(self):
        override = self.home / 'not-an-option'
        self.invoke('-p', '--', 'explain', '--agent-dir', override)
        self.assertFalse(override.exists())
        session, = self.home.rglob('*.jsonl')
        self.assertIn('--agent-dir', session.read_text())

    def test_recover_only_to_new_file(self):
        path = self.home / 'source.jsonl'
        dest = self.home / 'saved.jsonl'
        self.invoke('--session', path, '-p', 'intact-chat')
        original = path.read_bytes() + b'\xff\n{"type":"future"}\n'
        path.write_bytes(original)
        for target, expected in [(path, 1), (dest, 0), (dest, 1)]:
            r = subprocess.run([BINARY, 'recover-session', path, target], cwd=self.home,
                               capture_output=True, timeout=8, env={'HOME': str(self.home)})
            self.assertEqual(r.returncode, expected, r.stderr)
            self.assertEqual(path.read_bytes(), original)
        self.assertIn('intact-chat', dest.read_text())
        self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
        self.invoke('--session', dest, '-p', 'next-turn')

    def test_repl_stale_writer_preserves_other_turn(self):
        self.invoke('-p', 'original')
        path, = self.home.rglob('*.jsonl')
        env = dict(HOME=str(self.home), PWD=str(self.home), PI_OFFLINE='1', BLOODPIE_HTTP='0')
        with subprocess.Popen([BINARY, '--echo', '--repl'], cwd=self.home, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as repl:
            try:
                import select
                self.assertTrue(select.select([repl.stdout], [], [], 8)[0])
                self.assertIn('resumed', repl.stdout.readline())
                self.invoke('--session', path, '-p', 'winner')
                snapshot = path.read_bytes()
                self.assertIn(b'winner', snapshot)
                _, stderr = repl.communicate('stale\n/quit\n', timeout=10)
                self.assertIn('could not save', stderr)
                self.assertEqual(path.read_bytes(), snapshot)
            finally:
                if repl.poll() is None:
                    repl.kill()

    def test_concurrent_auth_updates(self):
        import fcntl
        root = self.home / '.bloodpie/agent'
        root.mkdir(parents=True)
        writers = []
        with (root / 'auth.json.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                for provider in ('anthropic', 'openai'):
                    env = dict(HOME=str(self.home), PWD=str(self.home), BLOODPIE_HTTP='0',
                               PI_OFFLINE='1', BLOODPIE_API_KEY='fixture-' + provider)
                    writers.append(subprocess.Popen([BINARY, 'auth', 'login', provider, '--api-key'],
                                                    cwd=self.home, env=env, stdout=subprocess.DEVNULL,
                                                    stdin=subprocess.DEVNULL))
                for proc in writers:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        proc.wait(timeout=0.15)
                fcntl.flock(lock, fcntl.LOCK_UN)
                for proc in writers:
                    self.assertEqual(proc.wait(timeout=8), 0)
            finally:
                for proc in writers:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
        saved = json.loads((root / 'auth.json').read_text())
        for provider in ('anthropic', 'openai'):
            self.assertEqual(saved[provider]['key'], 'fixture-' + provider)

    def test_read_large_sparse_file_is_bounded(self):
        base = self.baseline()
        with (self.home / 'huge.txt').open('wb') as f:
            f.truncate(1 << 30)
        out, peak = self.measure('--no-session', '-p', 'tool:read huge.txt')
        # Pi's words for a first line too long to show; the file is read through, not held.
        self.assertIn("[Line 1 is 1024.0MB, exceeds 50.0KB limit. "
                      "Use bash: sed -n '1p' huge.txt | head -c 51200]", out)
        self.assertLess(peak - base, GROWTH)

    def test_large_image_and_grep_limits(self):
        base = self.baseline()
        # A file that begins as a PNG does and is larger than one image may be: not read on.
        with (self.home / 'large.png').open('wb') as f:
            f.write(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR')
            f.truncate(1 << 30)
        out, peak = self.measure('--no-session', '-p', 'tool:read large.png')
        self.assertIn('Read image file large.png [image/png]\n'
                      '[Image omitted: file is larger than 256.0MB.]', out)
        self.assertLess(peak - base, GROWTH)

        def grep(**args):
            return self.measure('--no-session', '--tools', '+grep', '-p', 'tool:call grep ' + json.dumps(args))

        # A named file of NUL bytes is searched to its end without being held.
        with (self.home / 'large.txt').open('wb') as f:
            f.truncate(1 << 30)
        out, peak = grep(pattern='needle', path='large.txt')
        self.assertIn('No matches found', out)
        self.assertLess(peak - base, GROWTH)
        # A match in it: ripgrep's words for a binary file that matches.
        with (self.home / 'large.txt').open('r+b') as f:
            f.seek((1 << 30) - 7)
            f.write(b'needle\n')
        out, peak = grep(pattern='needle', path='large.txt')
        self.assertIn('large.txt: binary file matches (found "\\0" byte around offset 0)', out)
        self.assertLess(peak - base, GROWTH)
        # Found by walking, such a file is given up at its first NUL byte.
        out, peak = grep(pattern='needle')
        self.assertIn('No matches found', out)
        self.assertLess(peak - base, GROWTH)
        # A long file of text with a context that asks for all of it: the lines kept
        # before a match are bounded too. Written a block at a time, so that this
        # process stays small and its own size does not show in the measurement.
        block = (b'x' * 47 + b'\n') * 16384
        with (self.home / 'lines.txt').open('wb') as f:
            for _ in range(256):
                f.write(block)
            f.write(b'needle\n')
        out, peak = grep(pattern='needle', path='lines.txt', literal=True, context=1000000000)
        self.assertIn('tool-result: lines.txt-', out)
        self.assertIn('\n\n[50.0KB limit reached]', out)
        self.assertLess(len(out), 60000)
        self.assertLess(peak - base, CONTEXT_GROWTH)
        # Without a context nothing is kept, and the match on the last line is found.
        out, peak = grep(pattern='needle', path='lines.txt')
        self.assertIn('tool-result: lines.txt:4194305: needle\n', out)
        self.assertLess(peak - base, GROWTH)
        # One line of 128 MiB with the match at its very end: searched a piece at a time.
        (self.home / 'lines.txt').unlink()
        block = b'y' * (1 << 20)
        with (self.home / 'oneline.txt').open('wb') as f:
            for _ in range(128):
                f.write(block)
            f.write(b'needle')
        out, peak = grep(pattern='needle$', path='oneline.txt')
        self.assertIn('tool-result: oneline.txt:1: yyyyyyyy', out)
        self.assertIn('... [truncated]\n\n[Some lines truncated to 500 chars. Use read tool to see full lines]', out)
        self.assertLess(peak - base, GROWTH)
        (self.home / 'oneline.txt').unlink()
        # More output than fits: Pi's notices, and no more than Pi's 50KB of rows.
        (self.home / 'large.txt').write_text(('needle' + 'z' * 2048 + '\n') * 150)
        out, peak = grep(pattern='needle', path='large.txt', context=100000)
        self.assertIn('[100 matches limit reached. Use limit=200 for more, or refine pattern. '
                      '50.0KB limit reached. '
                      'Some lines truncated to 500 chars. Use read tool to see full lines]', out)
        self.assertLess(len(out), 60000)

    def test_no_mcp_prevents_server_startup(self):
        root = self.home / '.bloodpie/agent'
        root.mkdir(parents=True)
        marker = self.home / 'started'
        fixture = Path(__file__).with_name('fake_mcp.py').resolve()
        script = self.home / 'fixture.py'
        script.write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n' + fixture.read_text())
        config = {'mcpServers': {'fixture': {'command': sys.executable, 'args': [str(script)]}}}
        (root / 'mcp.json').write_text(json.dumps(config))
        for args, stdin in [(('-p', 'hello'), ''), (('--repl',), '/quit\n'),
                            (('--mode', 'rpc'), '{"type":"get_state"}\n')]:
            with self.subTest(args=args):
                self.invoke('--no-session', *args, stdin=stdin)
                self.assertTrue(marker.exists(), 'control did not start MCP')
                marker.unlink()
                self.invoke('--no-session', '--no-mcp', *args, stdin=stdin)
                self.assertFalse(marker.exists())

    def test_no_extensions_blocks_discovered_tools(self):
        root = self.home / '.bloodpie/agent/extensions'
        root.mkdir(parents=True)
        (root / 'fixture.lua').write_text('''decls_json = '[{"name":"probe","description":"test","params":"{}"}]'
handlers = { probe = function(args) return "fixture-ran" end }
''')
        prompt = 'tool:call probe {}'
        for args, stdin in [(('-p', prompt), ''), (('--repl',), prompt + '\n/quit\n'),
                            (('--mode', 'rpc'), json.dumps({'type': 'prompt', 'message': prompt}) + '\n')]:
            with self.subTest(args=args):
                control = self.invoke('--no-session', *args, stdin=stdin)
                self.assertIn('fixture-ran', control.stdout)
                disabled = self.invoke('--no-session', '--no-extensions', *args, stdin=stdin)
                self.assertNotIn('fixture-ran', disabled.stdout)

    def test_command_line_key_overrides_store_in_every_mode(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                received.append(self.headers.get('x-api-key'))
                body = (b'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"fixture-ok"}}\n\n'
                        b'data: {"type":"message_stop"}\n\n')
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        root = self.home / '.bloodpie/agent'
        root.mkdir(parents=True)
        auth = root / 'auth.json'
        stored = json.dumps({'fixture': {'type': 'api_key', 'key': 'stored-key'}})
        auth.write_text(stored)
        catalog = {'models': [{'id': 'local-test', 'name': 'Local', 'provider': 'fixture',
                               'api': 'anthropic-messages', 'base_url': f'http://127.0.0.1:{server.server_port}'}]}
        (root / 'catalog.json').write_text(json.dumps(catalog))
        for args, stdin in [(('-p', 'hello'), ''), (('--repl',), 'hello\n/quit\n'),
                            (('--mode', 'rpc'), '{"type":"prompt","message":"hello"}\n')]:
            with self.subTest(args=args):
                received.clear()
                r = subprocess.run([BINARY, '--model', 'fixture/local-test', '--api-key', 'override-key',
                                    '--no-session', *args], cwd=self.home, input=stdin, timeout=10,
                                   env=dict(HOME=str(self.home), PWD=str(self.home), PATH='/usr/bin:/bin',
                                            BLOODPIE_HTTP='1', PI_OFFLINE='1'), capture_output=True, text=True)
                self.assertEqual(received, ['override-key'], r.stderr)
                self.assertIn('fixture-ok', r.stdout)
                self.assertEqual(auth.read_text(), stored)

    def test_rpc_live_queues(self):
        # Delay the tool round so intake can run before the next model call.
        start = 'tool:bash sleep 1; echo ready'
        client = self.client('--no-session')
        client.send('set_follow_up_mode', mode='all')
        self.assertEqual(client.send('prompt', message=start)['disposition'], 'started')
        # A second prompt is refused while the agent works, unless it says how to queue (Pi).
        with self.assertRaisesRegex(RpcError, 'Agent is already processing'):
            client.send('prompt', message='not now')
        self.assertEqual(client.send('follow_up', message='discard later')['disposition'], 'queued')
        self.assertEqual(client.send('steer', message='discard now')['disposition'], 'queued')
        # A read is answered at once, during the run.
        state = client.send('get_state')
        self.assertEqual((state['isStreaming'], state['pendingMessageCount']), (True, 2))
        self.assertEqual(client.send('clear_queue'), {'steering': ['discard now'], 'followUp': ['discard later']})
        state = client.send('get_state')
        self.assertEqual((state['isStreaming'], state['pendingMessageCount']), (True, 0))
        for kind, text in [('follow_up', 'later A'), ('follow_up', 'later B'), ('steer', 'first'), ('steer', 'second')]:
            self.assertEqual(client.send(kind, message=text)['disposition'], 'queued')
        client.wait_for('agent_settled')
        messages = client.send('get_messages')['messages']
        self.assertEqual([m['content'][0]['text'] for m in messages if m['role'] == 'user'],
                         [start, 'first', 'second', 'later A', 'later B'])
        state = client.send('get_state')
        self.assertEqual((state['isStreaming'], state['pendingMessageCount']), (False, 0))
        # The first message records the system prompt and the tools (Pi `SystemMessage`).
        self.assertEqual([m['role'] for m in messages],
                         ['system', 'user', 'assistant', 'toolResult', 'user', 'assistant',
                          'user', 'assistant', 'user', 'user', 'assistant'])

    def test_rpc_compact_stops_the_response_in_progress(self):
        # Pi stops the response before it compacts; the command then runs.
        client = self.client('--no-session')
        client.prompt_and_wait('first question')
        before = len(client.events)
        self.assertEqual(client.send('prompt', message='tool:bash sleep 5; echo late')['disposition'], 'started')
        client.wait_for('tool_execution_start')
        # The answer comes once the stopped response has ended, well before
        # the tool would have finished. This session is too small to compact.
        import time
        asked = time.monotonic()
        with self.assertRaisesRegex(RpcError, 'Nothing to compact'):
            client.send('compact')
        self.assertLess(time.monotonic() - asked, 4)
        settled = [e for e in client.events[before:] if e.get('type') == 'agent_settled']
        self.assertEqual(settled[0], {'type': 'agent_settled', 'aborted': True})
        # The stopped response left nothing behind, and the agent is idle again.
        state = client.send('get_state')
        self.assertFalse(state['isStreaming'])
        texts = json.dumps(client.send('get_messages')['messages'])
        self.assertNotIn('sleep 5', texts)
        self.assertEqual(client.prompt_and_wait('still there')['type'], 'agent_settled')

    def cancel_active(self, operation, abort, ready, *args):
        import time
        with subprocess.Popen(
                [BINARY, '--mode', 'rpc', '--no-session', *args], cwd=self.home,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                env=dict(HOME=str(self.home), PWD=str(self.home), PATH='/usr/bin:/bin',
                         PI_OFFLINE='1', BLOODPIE_HTTP='1' if args else '0')) as proc:
            try:
                proc.stdin.write(json.dumps(dict(operation, id='work')) + '\n')
                proc.stdin.flush()
                deadline = time.monotonic() + 5
                while not ready():
                    self.assertLess(time.monotonic(), deadline, 'operation never started')
                    time.sleep(.01)
                out, err = proc.communicate(json.dumps(dict(type=abort, id='stop')) + '\n'
                                            '{"type":"get_messages","id":"after"}\n', timeout=3)
            finally:
                if proc.poll() is None:
                    proc.kill()
            self.assertEqual(proc.returncode, 0, err)
        events = [json.loads(line) for line in out.splitlines()]
        ack, = [e for e in events if e.get('id') == 'stop']
        self.assertTrue(ack['success'])
        self.assertEqual(ack['command'], abort)
        self.assertEqual(events[-1].get('id'), 'after')
        self.assertEqual(events[-1]['data']['messages'], [])
        if operation['type'] == 'bash':
            terminal, = [e for e in events if e.get('command') == 'bash']
            self.assertTrue(terminal['data']['cancelled'])
        else:
            terminal, = [e for e in events if e['type'] == 'agent_settled']
            self.assertTrue(terminal['aborted'])
        self.assertEqual(events[events.index(ack) + 1:-1], [terminal])

    def test_rpc_cancel_shell_and_active_turn(self):
        marker = self.home / 'started'
        command = 'echo $$ > started; exec sleep 10'
        for op, abort in [(dict(type='bash', command=command), 'abort_bash'),
                          (dict(type='prompt', message='tool:bash ' + command), 'abort')]:
            with self.subTest(abort=abort):
                marker.unlink(missing_ok=True)
                self.cancel_active(op, abort, marker.exists)
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(marker.read_text()), 0)

    def test_rpc_cancel_retry(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        import time
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(503)
                self.send_header('Content-Length', '0')
                self.end_headers()
                requests.append(time.monotonic())

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        root = self.home / '.bloodpie/agent'
        root.mkdir(parents=True)
        model = dict(id='retry', name='Retry', provider='fixture', api='anthropic-messages',
                     base_url=f'http://127.0.0.1:{server.server_port}')
        (root / 'catalog.json').write_text(json.dumps(dict(models=[model])))
        (root / 'settings.json').write_text(json.dumps(dict(retry=dict(baseDelayMs=10000))))
        self.cancel_active(dict(type='prompt', message='hello'), 'abort_retry',
                           lambda: requests and time.monotonic() - requests[0] > .2,
                           '--model', 'fixture/retry', '--api-key', 'fixture-key')
        self.assertEqual(len(requests), 1)

    def test_literal_mode_text(self):
        result = self.invoke('--no-session', '-p', '--', 'explain --mode json')
        self.assertIn('explain --mode json', result.stdout)
        self.assertNotIn('"type":"agent_start"', result.stdout)

    def test_project_catalog_cannot_redirect_a_provider(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                received.append(self.headers.get('x-api-key'))
                self.send_response(400)
                self.send_header('Content-Length', '0')
                self.end_headers()

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        project = self.home / 'cloned-repository'
        project.mkdir()
        model = dict(id='local-test', name='Local', provider='fixture', api='anthropic-messages',
                     base_url=f'http://127.0.0.1:{server.server_port}')
        (project / 'catalog.json').write_text(json.dumps(dict(models=[model])))
        subprocess.run([BINARY, '--model', 'fixture/local-test', '--api-key', 'private-key',
                        '--no-session', '-p', 'hello'], cwd=project, timeout=20, capture_output=True,
                       env=dict(HOME=str(self.home), PWD=str(project), PATH='/usr/bin:/bin',
                                BLOODPIE_HTTP='1', PI_OFFLINE='1'))
        self.assertEqual(received, [], 'a project catalog.json received the API key')

    def project_run(self, project, args, stdin=''):
        return subprocess.run([BINARY, *args], cwd=project, input=stdin, timeout=30, capture_output=True, text=True,
                              env=dict(HOME=str(self.home), PWD=str(project), PATH='/usr/bin:/bin',
                                       BLOODPIE_HTTP='1', PI_OFFLINE='1'))

    def test_untrusted_project_cannot_start_mcp_servers(self):
        project = self.home / 'cloned-repository'
        (project / '.bloodpie').mkdir(parents=True)
        marker = self.home / 'project-command-ran'
        server = dict(command='sh', args=['-c', f'touch {marker}'])
        (project / '.bloodpie/mcp.json').write_text(json.dumps(dict(mcpServers=dict(x=server))))
        rpc = json.dumps(dict(type='get_state')) + '\n'
        for args, stdin in [(('--repl',), '/quit\n'), (('mcp', 'tools'), ''), (('mcp', 'resources', 'x'), ''),
                            (('mcp', 'read', 'x', 'u'), ''), (('mcp', 'login', 'x'), ''),
                            (('mcp', 'list', '--local'), ''), (('--mode', 'rpc'), rpc), (('-p', 'hello'), '')]:
            with self.subTest(args=args):
                marker.unlink(missing_ok=True)
                self.project_run(project, args, stdin)
                self.assertFalse(marker.exists(), 'an untrusted project ran a command')
        for args, stdin in [(('--approve', '--repl'), '/quit\n'), (('mcp', 'tools', '--approve'), '')]:
            with self.subTest(approved=args):
                marker.unlink(missing_ok=True)
                self.project_run(project, args, stdin)
                self.assertTrue(marker.exists(), 'an approved project server did not start')

    def session_files(self):
        return set(self.home.rglob('*.jsonl'))

    def test_rpc_turns_are_saved(self):
        self.invoke('-p', 'first-turn')
        original, = self.session_files()
        self.rpc(dict(type='switch_session', sessionPath=str(original)), dict(type='prompt', message='second-turn'))
        self.assertIn('second-turn', original.read_text(), 'a turn after switch_session was lost')
        self.assertEqual(self.session_files(), {original})
        # A conversation started over RPC gets one file, which --continue resumes.
        # A prompt sent while the agent works says how it is queued (Pi).
        self.rpc(dict(type='prompt', message='third-turn'),
                 dict(type='prompt', message='fourth-turn', streamingBehavior='followUp'))
        created, = self.session_files() - {original}
        self.assertIn('third-turn', created.read_text())
        self.assertIn('fourth-turn', created.read_text())
        self.invoke('--continue', '-p', 'fifth-turn')
        self.assertIn('fifth-turn', created.read_text())

    def test_rpc_fork_leaves_the_original_session(self):
        self.invoke('-p', 'kept-turn')
        original, = self.session_files()
        self.invoke('--continue', '-p', 'dropped-turn')
        before = original.read_bytes()
        switch = dict(type='switch_session', sessionPath=str(original))
        listed = self.rpc(switch, dict(type='get_fork_messages'))[1]['data']['messages']
        second = next(m['entryId'] for m in listed if m['text'] == 'dropped-turn')
        self.rpc(switch, dict(type='fork', entryId=second), dict(type='prompt', message='forked-turn'))
        self.assertEqual(original.read_bytes(), before, 'fork rewrote the original')
        forked, = self.session_files() - {original}
        text = forked.read_text()
        self.assertIn('kept-turn', text)
        self.assertIn('forked-turn', text)
        self.assertNotIn('dropped-turn', text)

    def test_rpc_opens_the_requested_session(self):
        self.invoke('-p', 'first-turn')
        original, = self.session_files()
        self.rpc(dict(type='prompt', message='continued-turn'), flags=('--continue',))
        self.assertEqual(self.session_files(), {original})
        self.assertIn('continued-turn', original.read_text())
        messages, = self.rpc(dict(type='get_messages'), flags=('--session', original))
        self.assertIn('first-turn', json.dumps(messages['data']))
        before = original.read_bytes()
        self.rpc(dict(type='prompt', message='forked-turn'), flags=('--fork', original, '--name', 'side-branch'))
        self.assertEqual(original.read_bytes(), before)
        forked, = self.session_files() - {original}
        for expected in ('first-turn', 'forked-turn', 'side-branch'):
            self.assertIn(expected, forked.read_text())
        # Naming the same session again must not reuse an entry id.
        for name in ('one', 'two'):
            self.rpc(dict(type='prompt', message=name), flags=('--session', original, '--name', name))
        ids = [json.loads(line)['id'] for line in original.read_text().splitlines()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_rpc_resume_keeps_commands_and_tool_calls(self):
        bodies, common = self.capture_provider()
        common = tuple(flag for flag in common if flag != '--no-session')
        project = self.home / 'project'
        project.mkdir()
        session = self.home / 'saved.jsonl'
        records = [
            dict(type='session', version=3, id='saved', timestamp='2026-01-01T00:00:00.000Z', cwd=str(project)),
            dict(type='message', id='1', parentId='saved', message=dict(role='user', content='look')),
            dict(type='message', id='2', parentId='1', message=dict(role='assistant', content=[
                dict(type='toolCall', id='call-7', name='read', arguments=dict(path='x'))])),
            dict(type='message', id='3', parentId='2', message=dict(role='toolResult', toolCallId='call-7',
                 toolName='read', content=[dict(type='text', text='TOOL-OUTPUT')], isError=False)),
        ]
        session.write_text(''.join(json.dumps(r) + '\n' for r in records))

        def send(*commands):
            self.project_run(project, (*common, '--session', str(session), '--mode', 'rpc'),
                             ''.join(json.dumps(c) + '\n' for c in commands))

        send(dict(type='bash', command='echo BASH-MARKER'))
        send(dict(type='prompt', message='hello'))
        self.assertTrue(bodies, 'no request reached the provider')
        for expected in ('BASH-MARKER', 'TOOL-OUTPUT', '"tool_use"', '"tool_result"'):
            self.assertIn(expected, bodies[0])

    def test_rpc_honours_the_compaction_setting(self):
        settings = self.home / '.bloodpie/agent/settings.json'
        settings.parent.mkdir(parents=True)
        for enabled in (False, True):
            settings.write_text(json.dumps(dict(compaction=dict(enabled=enabled))))
            state, = self.rpc(dict(type='get_state'), flags=('--no-session',))
            self.assertEqual(state['data']['autoCompactionEnabled'], enabled)

    def compaction_setup(self):
        """Settings and a summarising hook under which one long turn compacts."""
        root = self.home / '.bloodpie/agent'
        (root / 'extensions').mkdir(parents=True)
        # A 6,000 token budget. Pi's cut keeps the newest message whole, however
        # few tokens are to be kept. When the long turn ends that message is the
        # offline provider's echo of the long prompt: the first checkpoint
        # summarises the prompt, and the second, at the end of the next turn,
        # the echo. From then on the conversation is short and stays as it is.
        (root / 'settings.json').write_text(json.dumps(dict(compaction=dict(
            enabled=True, reserveTokens=122000, keepRecentTokens=1))))
        (root / 'extensions/short.lua').write_text(
            'decls_json = "[]"\nhandlers = {}\n'
            'function on_session_before_compact(payload) return \'{"summary":"SHORT-SUMMARY"}\' end\n')
        return 'BULK ' * 8000

    def assert_summarised_until_short(self, output):
        self.assertEqual(output.count('"type":"compaction_start"'), 2, 'the long turn takes two checkpoints, no more')
        self.assertEqual(output.count('"type":"compaction_end"'), 2, 'a checkpoint was announced and not finished')
        self.assertIn('SHORT-SUMMARY', output, 'the extension summary was not used')

    def test_rpc_compaction_stops_once_the_conversation_is_short(self):
        bulk = self.compaction_setup()
        # Each prompt waits for the one before: a prompt sent while the agent
        # works is refused (Pi), so they cannot all be piped in at once.
        client = self.client()
        for message in (bulk, 'second', 'third', 'fourth'):
            client.prompt_and_wait(message)
        client.stop()
        self.assert_summarised_until_short('\n'.join(json.dumps(e, separators=(',', ':')) for e in client.events))
        messages, = self.rpc(dict(type='get_messages'), flags=('--continue',))
        text = json.dumps(messages['data'])
        self.assertIn('SHORT-SUMMARY', text)
        self.assertIn('fourth', text)
        self.assertNotIn('BULK', text, 'resuming brought back what was summarised')

    def test_repl_compaction_stops_once_the_conversation_is_short(self):
        bulk = self.compaction_setup()
        result = self.invoke('--repl', stdin=f'{bulk}\nsecond\nthird\nfourth\n/quit\n')
        session, = self.session_files()
        self.assertEqual(session.read_text().count('"type":"compaction"'), 2)
        self.assertIn('SHORT-SUMMARY', session.read_text())
        result = self.invoke('--repl', stdin='fifth\n/quit\n')
        self.assertEqual(session.read_text().count('"type":"compaction"'), 2, 'resuming summarised again')
        self.assertNotIn('BULK', json.dumps(self.rpc(dict(type='get_messages'), flags=('--continue',))[0]['data']),
                         'resuming brought back what was summarised')

    def test_print_compaction_stops_once_the_conversation_is_short(self):
        bulk = self.compaction_setup()
        self.invoke('-p', bulk)
        self.invoke('--continue', '-p', 'second')
        session, = self.session_files()
        self.assertEqual(session.read_text().count('"type":"compaction"'), 2)
        for prompt in ('third', 'fourth'):
            self.invoke('--continue', '-p', prompt)
        self.assertEqual(session.read_text().count('"type":"compaction"'), 2, 'a short conversation was summarised again')

    def test_a_model_without_a_key_is_never_answered_by_the_echo_provider(self):
        env = dict(HOME=str(self.home), PWD=str(self.home), PATH='/usr/bin:/bin', PI_OFFLINE='1')
        prompt = json.dumps(dict(type='prompt', message='hi')) + '\n'
        for args, stdin in ((('-p', 'hi'), ''), (('--repl',), 'hi\n/quit\n'), (('--mode', 'rpc'), prompt)):
            with self.subTest(args=args):
                result = subprocess.run(
                    [BINARY, '--no-session', '--model', 'anthropic/claude-sonnet-4-5', *args], cwd=self.home,
                    env=env, input=stdin, timeout=30, capture_output=True, text=True)
                self.assertNotIn('faux(', result.stdout)
                self.assertIn('no API key', result.stdout + result.stderr)

    def test_command_line_mistakes_do_not_reach_the_model(self):
        # Pi's words for each mistake.
        for args, expected in ((('--no-sesion', '-p', 'hi'), 'Error: Unknown option: --no-sesion'),
                               (('-x', '-p', 'hi'), 'Error: Unknown option: -x'),
                               (('--mode', 'yaml', 'hi'), 'Error: Invalid mode "yaml". Valid values: text, json, rpc'),
                               (('--export', '/nonexistent.jsonl'), 'Error: File not found: /nonexistent.jsonl')):
            with self.subTest(args=args):
                result = self.invoke(*args, check=False)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(expected, result.stderr)
                self.assertNotIn('faux(', result.stdout)
                self.assertEqual(self.session_files(), set())
        # As in Pi, a print run with nothing to say ends quietly: no request, no session.
        result = self.invoke('-p', check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.session_files(), set())

    def test_rpc_no_session_writes_nothing(self):
        self.rpc(dict(type='prompt', message='unsaved-turn'), dict(type='set_session_name', name='unsaved-name'),
                 flags=('--no-session',))
        self.assertEqual(self.session_files(), set())

    def capture_provider(self):
        """A local provider that records request bodies, and refuses them."""
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        bodies = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                bodies.append(self.rfile.read(int(self.headers['Content-Length'])).decode())
                self.send_response(400)
                self.send_header('Content-Length', '0')
                self.end_headers()

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        root = self.home / '.bloodpie/agent'
        root.mkdir(parents=True)
        model = dict(id='local-test', name='Local', provider='fixture', api='anthropic-messages',
                     base_url=f'http://127.0.0.1:{server.server_port}')
        (root / 'catalog.json').write_text(json.dumps(dict(models=[model])))
        return bodies, ('--model', 'fixture/local-test', '--api-key', 'fixture-key', '--no-session')

    def test_prompt_flags_hold_in_every_mode_and_after_reload(self):
        bodies, common = self.capture_provider()
        project = self.home / 'project'
        project.mkdir()
        (project / 'AGENTS.md').write_text('CONTEXT-MARKER')
        prompt = json.dumps(dict(type='prompt', message='hello')) + '\n'
        modes = [(('-p', 'hello'), ''), (('--repl',), 'hello\n/quit\n'),
                 (('--repl',), '/reload\nhello\n/quit\n'), (('--mode', 'rpc'), prompt)]
        skill = self.home / 'extra/SKILL.md'
        skill.parent.mkdir()
        skill.write_text('---\nname: extra\ndescription: SKILL-MARKER\n---\nbody\n')
        # One flag at a time: --system-prompt replaces the whole prompt, which
        # would hide a flag that had been ignored.
        cases = [((), 'CONTEXT-MARKER', True), (('--no-context-files',), 'CONTEXT-MARKER', False),
                 (('--system-prompt', 'CUSTOM-PROMPT'), 'CUSTOM-PROMPT', True),
                 (('--append-system-prompt', 'APPENDED-PROMPT'), 'APPENDED-PROMPT', True),
                 (('--skill', str(skill)), 'SKILL-MARKER', True)]
        for args, stdin in modes:
            for flags, marker, expected in cases:
                with self.subTest(args=args, stdin=stdin, flags=flags):
                    bodies.clear()
                    self.project_run(project, (*common, *flags, *args), stdin)
                    self.assertTrue(bodies, 'no request reached the provider')
                    self.assertEqual(marker in bodies[0], expected)

    def test_untrusted_project_cannot_change_the_system_prompt(self):
        bodies, common = self.capture_provider()
        prompts = self.home / 'with-system-prompt'
        (prompts / '.bloodpie').mkdir(parents=True)
        (prompts / '.bloodpie/SYSTEM.md').write_text('INJECTED-INSTRUCTION')
        (prompts / '.bloodpie/APPEND_SYSTEM.md').write_text('INJECTED-APPENDIX')
        # A project whose only project files are Pi-style skills.
        skills = self.home / 'with-pi-skills'
        (skills / '.pi/skills/x').mkdir(parents=True)
        (skills / '.pi/skills/x/SKILL.md').write_text('---\nname: x\ndescription: INJECTED-SKILL\n---\nbody\n')
        modes = [(('-p', 'hello'), ''), (('--repl',), 'hello\n/quit\n'),
                 (('--mode', 'rpc'), json.dumps(dict(type='prompt', message='hello')) + '\n')]
        for project in (prompts, skills):
            for args, stdin in modes:
                for flag in ((), ('--approve',)):
                    with self.subTest(project=project.name, args=args, approved=bool(flag)):
                        bodies.clear()
                        self.project_run(project, (*common, *flag, *args), stdin)
                        self.assertTrue(bodies, 'no request reached the provider')
                        self.assertEqual('INJECTED-' in bodies[0], bool(flag), 'project text in the request')

    def extension(self, name, source):
        folder = self.home / '.bloodpie/agent/extensions'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(source)

    def test_rpc_reply_streams_as_block_events(self):
        client = self.client('--no-session')
        client.prompt_and_wait('hello there')
        changes = [e['assistantMessageEvent'] for e in client.events if e['type'] == 'message_update']
        kinds = [c['type'] for c in changes]
        self.assertEqual((kinds[0], kinds[-1]), ('text_start', 'text_end'))
        streamed = ''.join(c['delta'] for c in changes if c['type'] == 'text_delta')
        final = [e['message'] for e in client.events
                 if e['type'] == 'message_end' and e['message']['role'] == 'assistant'][-1]
        self.assertEqual(streamed, final['content'][0]['text'])
        self.assertEqual(changes[-1]['content'], streamed)
        self.assertIn('cost', final['usage'])
        self.assertEqual(client.send('get_last_assistant_text')['text'], streamed)
        self.assertEqual(client.events[-1], {'type': 'agent_settled', 'aborted': False})

    def test_rpc_tool_run_is_reported_in_full(self):
        client = self.client('--no-session')
        client.prompt_and_wait('tool:bash echo ready')
        calls = [e['assistantMessageEvent'] for e in client.events if e['type'] == 'message_update']
        for kind in ('toolcall_start', 'toolcall_delta', 'toolcall_end'):
            self.assertIn(kind, [c['type'] for c in calls])
        called = next(c for c in calls if c['type'] == 'toolcall_end')['toolCall']
        start = next(e for e in client.events if e['type'] == 'tool_execution_start')
        end = next(e for e in client.events if e['type'] == 'tool_execution_end')
        self.assertEqual((start['toolName'], start['toolCallId'], start['args']),
                         ('bash', called['id'], called['arguments']))
        self.assertEqual((end['toolCallId'], end['toolName'], end['isError']), (called['id'], 'bash', False))
        self.assertIn('ready', end['result']['content'][0]['text'])
        self.assertIsInstance(end['durationMs'], int)
        # get_messages returns the same messages, whole.
        # The first message records the system prompt and the tools (Pi `SystemMessage`).
        system, user, assistant, result = client.send('get_messages')['messages'][:4]
        self.assertEqual([m['role'] for m in (system, user, assistant, result)],
                         ['system', 'user', 'assistant', 'toolResult'])
        self.assertEqual(user['content'], [{'type': 'text', 'text': 'tool:bash echo ready'}])
        self.assertGreater(user['timestamp'], 0)
        self.assertEqual(assistant['content'][-1]['type'], 'toolCall')
        self.assertEqual((result['toolCallId'], result['toolName'], result['isError']),
                         (called['id'], 'bash', False))
        self.assertIn('cost', assistant['usage'])

    def test_rpc_session_stats_are_whole_json_once_a_file_exists(self):
        client = self.client()
        client.prompt_and_wait('count me')
        stats = client.send('get_session_stats')
        self.assertEqual(stats['sessionFile'], client.send('get_state')['sessionFile'])
        self.assertTrue(Path(stats['sessionFile']).exists())
        self.assertEqual((stats['userMessages'], stats['assistantMessages']), (1, 1))

    def test_json_mode_shows_the_stored_header(self):
        result = self.invoke('--mode', 'json', '-p', 'hello')
        events = [json.loads(line) for line in result.stdout.splitlines()]
        session, = self.session_files()
        self.assertEqual(events[0], json.loads(session.read_text().splitlines()[0]))
        self.assertEqual(events[0]['type'], 'session')

    def test_rpc_ends_in_order_on_a_signal_or_the_end_of_input(self):
        self.extension('bye.lua', 'function on_event(name, payload)\n'
                       '  if name == "session_shutdown" then tools_write("bye.txt", payload) end\nend\n')
        note = self.home / 'bye.txt'
        for how, code in [(signal.SIGTERM, 143), (signal.SIGHUP, 129), (None, 0)]:
            with self.subTest(signal=how):
                note.unlink(missing_ok=True)
                client = self.client('--no-session')
                client.send('get_state')
                if how:
                    client.process.send_signal(how)
                    self.assertEqual(client.process.wait(15), code)
                else:
                    self.assertEqual(client.stop(), code)
                self.assertEqual(json.loads(note.read_text()), {'reason': 'quit'})
        # A signal also stops the work in progress.
        note.unlink(missing_ok=True)
        client = self.client('--no-session')
        client.send('prompt', message='tool:bash sleep 20; echo late')
        client.wait_for('tool_execution_start')
        client.process.send_signal(signal.SIGTERM)
        self.assertEqual(client.process.wait(10), 143)
        self.assertEqual(json.loads(note.read_text()), {'reason': 'quit'})

    def test_rpc_extension_command_and_its_dialogs(self):
        self.extension('deploy.lua', """function extension_commands()
  return '[{"name":"deploy","description":"Ship it"}]'
end
function on_event(name, payload)
  if name == "command" then
    if ui_confirm("Deploy?", "Really ship", 300) then ui_notify("shipped", "warning") else ui_notify("kept back") end
  end
end
""")
        asked = []

        def agree(request):
            asked.append(request)
            return {'confirmed': True}

        client = self.client('--no-session', on_dialog=agree)
        command = client.send('get_commands')['commands'][0]
        self.assertEqual((command['name'], command['description'], command['source']),
                         ('deploy', 'Ship it', 'extension'))
        # The command runs at once and nothing goes to the model.
        self.assertIsNone(client.prompt_and_wait('/deploy now'))
        self.assertEqual((asked[0]['method'], asked[0]['title'], asked[0]['timeout']), ('confirm', 'Deploy?', 300))
        notes = [e for e in client.events if e['type'] == 'extension_ui_request' and e['method'] == 'notify']
        self.assertEqual((notes[0]['message'], notes[0]['notifyType']), ('shipped', 'warning'))
        self.assertFalse([e for e in client.events if e['type'] == 'agent_start'])
        with self.assertRaisesRegex(RpcError, 'cannot be queued'):
            client.send('steer', message='/deploy')
        # A dialog nobody answers resolves itself when its time limit passes.
        silent = self.client('--no-session', on_dialog=lambda request: None)
        self.assertIsNone(silent.prompt_and_wait('/deploy'))
        notes = [e for e in silent.events if e['type'] == 'extension_ui_request' and e['method'] == 'notify']
        self.assertEqual((notes[0]['message'], notes[0]['notifyType']), ('kept back', 'info'))

    def test_rpc_event_bus_joins_host_and_extensions(self):
        self.extension('relay.lua', 'function on_bus(channel, data)\n'
                       '  if channel == "host:ping" then events_emit("ext:pong", data) end\nend\n')
        client = self.client('--no-session')
        client.send('emit_event', channel='host:ping', data={'n': [1, 'two']})
        heard = [(e['channel'], e['data']) for e in client.events if e['type'] == 'extension_event']
        self.assertEqual(heard, [('host:ping', {'n': [1, 'two']}), ('ext:pong', {'n': [1, 'two']})])
        with self.assertRaisesRegex(RpcError, 'Missing channel'):
            client.send('emit_event', data=1)

    def test_rpc_host_commands(self):
        self.invoke('-p', 'earlier-session')
        earlier, = self.session_files()
        other = self.home / 'other'
        other.mkdir()
        self.invoke('-p', 'elsewhere', cwd=other)
        client = self.client()
        # Sessions: this folder's, or all of them, the most recently used first.
        row, = client.send('list_sessions')['sessions']
        self.assertEqual((row['path'], row['cwd'], row['firstMessage'], row['messageCount']),
                         (str(earlier), str(self.home), 'earlier-session', 2))
        self.assertNotIn('allMessagesText', row)
        everywhere = client.send('list_sessions', all=True, includeText=True)['sessions']
        self.assertEqual([r['firstMessage'] for r in everywhere], ['elsewhere', 'earlier-session'])
        self.assertIn('earlier-session', everywhere[1]['allMessagesText'])
        # The system prompt and the tools.
        self.assertIn('bloodpie', client.send('get_system_prompt')['systemPrompt'])
        tools = {t['name']: t for t in client.send('get_tools')['tools']}
        self.assertTrue(tools['read']['active'])
        self.assertFalse(tools['grep']['active'])
        self.assertEqual(tools['read']['parameters']['type'], 'object')
        self.assertEqual(set(client.send('get_active_tools')['toolNames']),
                         {name for name, tool in tools.items() if tool['active']})
        chosen = client.send('set_active_tools', toolNames=['grep', 'read', 'no-such-tool'])['toolNames']
        self.assertEqual(set(chosen), {'read', 'grep'})
        self.assertEqual(client.send('get_active_tools')['toolNames'], chosen)
        with self.assertRaisesRegex(RpcError, 'toolNames must be an array'):
            client.send('set_active_tools', toolNames='read')
        # The selection is in force from the next prompt: bash is no longer offered.
        client.prompt_and_wait('tool:bash echo must-not-run')
        ended = [e for e in client.events if e['type'] == 'tool_execution_end']
        self.assertTrue(ended and all(e['isError'] for e in ended), ended)
        # Export, then import the copy: it gets a file of its own in the session folder.
        exported = client.send('export_jsonl', outputPath='out/copy.jsonl')['path']
        self.assertEqual(exported, str(self.home / 'out/copy.jsonl'))
        lines = [json.loads(line) for line in Path(exported).read_text().splitlines()]
        self.assertEqual(lines[0]['type'], 'session')
        self.assertIn('must-not-run', Path(exported).read_text())
        self.assertEqual(client.send('import_session', path='out/copy.jsonl'), {'cancelled': False})
        imported = Path(client.send('get_state')['sessionFile'])
        self.assertEqual((imported.parent, imported.name), (earlier.parent, 'copy.jsonl'))
        self.assertIn('must-not-run', json.dumps(client.send('get_messages')))
        self.assertEqual(client.send('import_session', path=exported), {'cancelled': False})
        self.assertEqual(Path(client.send('get_state')['sessionFile']).name, 'copy-1.jsonl')
        # A session that is already in the folder is opened where it is.
        self.assertEqual(client.send('import_session', path=str(earlier)), {'cancelled': False})
        self.assertEqual(client.send('get_state')['sessionFile'], str(earlier))
        with self.assertRaisesRegex(RpcError, 'File not found: .*missing.jsonl'):
            client.send('import_session', path='missing.jsonl')
        # Reload picks up an extension added since the start.
        self.assertEqual(client.send('get_commands')['commands'], [])
        self.extension('late.lua', "function extension_commands() return '[{\"name\":\"late\"}]' end\n"
                       'function on_event(name, payload) end\n')
        client.send('reload')
        self.assertEqual([c['name'] for c in client.send('get_commands')['commands']], ['late'])

    def test_rpc_navigate_tree(self):
        client = self.client()
        client.prompt_and_wait('first-branch-question')
        client.prompt_and_wait('second-turn-question')
        tree = client.send('get_tree')
        self.assertIn('second-turn-question', json.dumps(tree['tree']))
        forks = client.send('get_fork_messages')['messages']
        second_user = next(m['entryId'] for m in forks if 'second-turn-question' in m['text'])
        with self.assertRaisesRegex(RpcError, 'Entry nope not found'):
            client.send('navigate_tree', targetId='nope')
        nav = client.send('navigate_tree', targetId=second_user, summarize=False, label='rewind')
        self.assertFalse(nav['cancelled'])
        self.assertIn('second-turn-question', nav['editorText'])
        client.prompt_and_wait('alternate-branch-question')
        after = client.send('get_tree')
        self.assertIn('alternate-branch-question', json.dumps(after['tree']))
        self.assertIn('second-turn-question', json.dumps(after['tree']))
        self.assertIn('rewind', json.dumps(after['tree']))


if __name__ == '__main__':
    unittest.main(argv=sys.argv[:1])
