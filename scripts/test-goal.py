"""Linux systemd user-service integration tests. Uses only a loopback model."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

BINARY = Path(sys.argv[1] if len(sys.argv) > 1 else './bloodpie').resolve()


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.headers['x-api-key'] == 'fixture-only'
        self.server.calls.append(self.rfile.read(int(self.headers['content-length'])))
        text = self.server.answer
        events = [{'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': text}},
                  {'type': 'message_stop'}]
        if self.server.priced:
            events.insert(0, {'type': 'message_start', 'message': {'usage': {'input_tokens': 100}}})
            events.insert(-1, {'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'},
                               'usage': {'output_tokens': 20}})
        body = ''.join('data: ' + json.dumps(event) + '\n\n' for event in events).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Goals(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {k: os.environ[k] for k in ('PATH', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS') if k in os.environ}
        self.env.update(HOME=str(self.root), PWD=str(self.root))
        self.plan = self.root / 'todo.md'
        self.plan.write_text('```md\n- [ ] example\n```\n- [x] done\n- [ ] first\n- [ ] second\n')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Provider)
        self.server.answer = 'GOAL_READY: fixture tested'
        self.server.calls = []
        self.server.priced = False
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        agent = self.root / '.bloodpie/agent'
        agent.mkdir(parents=True)
        (agent / 'auth.json').write_text('{"fixture":{"type":"api_key","key":"fixture-only"}}')
        model = dict(id='test', name='Test', provider='fixture', api='anthropic-messages',
                     input_micro=1000000, output_micro=1000000,
                     base_url=f'http://127.0.0.1:{self.server.server_port}')
        (agent / 'catalog.json').write_text(json.dumps({'models': [model]}))
        self.addCleanup(self.cli, 'stop', check=False)

    def cli(self, *args, check=True):
        result = subprocess.run([BINARY, 'goal', *args, '--json'], cwd=self.root, env=self.env,
                                timeout=20, capture_output=True, text=True)
        if not check:
            return result.returncode
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def start(self, *flags, verify='/bin/true'):
        return self.cli('start', self.plan, '--model', 'fixture/test', '--verify', verify,
                        '--allow-unpriced', '--seconds', '45', '--memory-mib', '256', *flags)

    def wait(self, status):
        for _ in range(60):
            state = self.cli('status')
            if state['status'] == status:
                return state
            if state['status'] in ('completed', 'interrupted', 'blocked'):
                break
            time.sleep(.1)
        self.fail(state)

    def test_completion(self):
        self.assertEqual(self.start('--dry-run')['task'], 'first')
        self.assertFalse(self.server.calls)
        self.start()
        result = self.wait('completed')
        self.assertEqual(result['steps'], 2)
        self.assertEqual(self.plan.read_text().count('[x]'), 3)
        self.assertIn('[ ] example', self.plan.read_text())
        self.assertEqual(Path(result['checkpoint']).stat().st_mode & 0o777, 0o600)

    def test_pause_resume_stop(self):
        self.start(verify='/bin/sleep 2')
        self.wait('verifying')
        self.assertNotEqual(self.cli('start', self.plan, '--verify', '/bin/true', check=False), 0)
        self.cli('pause')
        self.assertEqual(self.wait('paused')['task'], 'second')
        self.cli('resume')
        self.wait('verifying')
        self.assertEqual(self.cli('stop')['status'], 'stopped')
        self.assertIn('[ ] second', self.plan.read_text())

    def test_failure_and_retry_cap(self):
        original = self.plan.read_bytes()
        self.start(verify='/bin/false')
        self.assertEqual(self.wait('blocked')['steps'], 2)
        self.assertEqual(original, self.plan.read_bytes())

    def test_concurrent_edit(self):
        self.start(verify='/bin/sleep 1')
        self.wait('verifying')
        self.plan.write_text('- [ ] external edit\n')
        self.wait('blocked')
        self.assertEqual(self.plan.read_text(), '- [ ] external edit\n')

    def test_step_budget(self):
        self.start('--max-steps', '1')
        self.assertEqual(self.wait('blocked')['remaining'], 1)
        self.assertNotEqual(self.cli('resume', check=False), 0)

    def test_timeout(self):
        self.start('--seconds', '2', verify='/bin/sleep 20')
        self.assertIn('Time limit', self.wait('blocked')['reason'])
        self.assertNotEqual(self.cli('resume', check=False), 0)
        self.assertIn('[ ] first', self.plan.read_text())

    def test_retry_then_pass(self):
        self.plan.write_text('- [ ] only\n')
        script = self.root / 'retry.py'
        script.write_text('from pathlib import Path\np = Path("tried")\nif not p.exists():\n p.touch()\n print("retry-marker")\n exit(1)\n')
        self.start(verify='python3 retry.py')
        self.assertEqual(self.wait('completed')['steps'], 2)
        self.assertIn(b'retry-marker', self.server.calls[-1])

    def test_cost_budget(self):
        self.server.priced = True
        self.cli('start', self.plan, '--model', 'fixture/test', '--verify', '/bin/true',
                 '--budget-usd', '0.000001')
        result = self.wait('blocked')
        self.assertGreater(result['spent_micro'], 0, result['reason'])
        self.assertEqual(result['remaining'], 1)
        self.assertEqual(len(self.server.calls), 1)

    def test_unpriced_default_stops(self):
        self.cli('start', self.plan, '--model', 'fixture/test', '--verify', '/bin/true')
        self.assertIn('No price', self.wait('blocked')['reason'])
        self.assertEqual(len(self.server.calls), 1)

    def test_restart_during_verification(self):
        self.plan.write_text('- [ ] only\n')
        self.start(verify='/bin/sleep 1')
        unit = self.wait('verifying')['unit']
        subprocess.run(['systemctl', '--user', 'kill', '--kill-whom=main', '--signal=KILL', unit],
                       check=True, timeout=5)
        self.wait('completed')
        self.assertEqual(len(self.server.calls), 1, 'verification restart repeated an agent turn')

    def test_terminal_controls_share_cli_state(self):
        import fcntl
        import pty
        import select
        import struct
        import termios

        def expect(marker):
            captured = bytearray()
            deadline = time.monotonic() + 8
            while marker not in captured:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([master], [], [], left)[0]:
                    self.fail((binary, marker, captured[-650:]))
                captured.extend(os.read(master, 65536))

        self.plan = self.plan.rename(self.root / 'my tasks.md')
        for binary in (BINARY, BINARY.with_name('bloodpie-tui')):
            self.plan.write_text('- [ ] first\n- [ ] second\n')
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 32, 150, 0, 0))
            proc = subprocess.Popen([binary], cwd=self.root, env=dict(self.env, TERM='xterm-256color'),
                                    stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
            os.close(slave)
            try:
                expect(b'Enter sends')
                os.write(master, b'/goal\r')
                expect(b'Goals run outside')
                args = b'/goal start "my tasks.md" --model fixture/test --verify "sleep 2" --allow-unpriced'
                os.write(master, args + b' --dry-run\r')
                expect(b'preview:')
                os.write(master, args + b'\r')
                expect(b'starting:')
                state = self.wait('verifying')
                self.assertEqual(Path(state['binary']), BINARY)
                os.write(master, b'/goal status\r')
                expect(b'verifying:')
                os.write(master, b'/goal pause\r')
                expect(b'pausing:')
                self.wait('paused')
                os.write(master, b'/goal resume\r')
                expect(b'starting:')
                self.wait('verifying')
                os.write(master, b'/goal stop\r')
                expect(b'stopped:')
                self.wait('stopped')
                os.write(master, b'\x04')
                self.assertEqual(proc.wait(timeout=5), 0)
            finally:
                os.close(master)
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def test_agent_blocked(self):
        self.server.answer = 'GOAL_BLOCKED: missing fixture'
        self.start()
        self.assertIn('missing fixture', self.wait('blocked')['reason'])
        self.assertIn('[ ] first', self.plan.read_text())


if __name__ == '__main__':
    unittest.main(argv=sys.argv[:1])
