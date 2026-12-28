"""Offline safety regression tests. No real compiler, systemd job or provider."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('goal_fixture', ROOT / 'bloodpie-goal.py')
goal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(goal)
mem = goal.memory


class Fixture(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.base = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.callback(os.chdir, Path.cwd())
        os.chdir(self.base)
        stack.callback(signal.signal, signal.SIGALRM, signal.getsignal(signal.SIGALRM))
        self.plan = self.base / 'todo.md'
        self.original = b'- [x] earlier\r\n- [ ] pending\r\n'
        self.plan.write_bytes(self.original)
        self.folder = self.base / 'bloodpie/goals' / goal.digest(os.fsencode(self.base))
        self.folder.mkdir(parents=True)
        (self.folder / 'prior-receipt').write_text('retained')
        self.token = 'abc'
        self.state = dict(status='starting', token=self.token, unit='fake.service',
                          deadline=time.time()+90, memory_mib=3072, cpu_percent=100,
                          checklist=str(self.plan), before=goal.digest(self.original),
                          verify=['fixture-check', 'private-test-value'], task='pending',
                          model='fake', steps=4, max_steps=10, attempt=0, attempts=2,
                          total=2, remaining=1, spent_micro=777, budget_micro=1200000,
                          allow_unpriced=False, binary='fixture-agent')
        self.parent = self.base / 'groups/parent'
        self.group = self.parent / 'goal'
        self.group.mkdir(parents=True)
        for d in (self.parent, self.group):
            for key, val in [('memory.max', 3072<<20), ('memory.high', 'max'), ('memory.current', 0),
                             ('memory.swap.max', 512<<20), ('memory.swap.current', 0),
                             ('memory.events', 'oom 0\noom_kill 0\n'), ('cpu.max', '100000 100000')]:
                (d/key).write_text(str(val))
        stack.enter_context(patch.object(mem, 'ROOT', self.parent.parent))
        stack.enter_context(patch.object(mem, 'group', return_value=self.group))
        stack.enter_context(patch.object(mem, 'pressure', return_value=dict(some=0, full=0)))
        stack.enter_context(patch.object(mem, 'host_available', return_value=12000))
        stack.enter_context(patch.dict(os.environ, {'XDG_RUNTIME_DIR':str(self.base),
                                                   'XDG_STATE_HOME':str(self.base), 'PATH':str(self.base)}))
        self.calls = []
        self.commands = stack.enter_context(patch.object(goal, 'bounded_command', side_effect=self.command))
        self.hook = None
        self.verify_code = 0
        self.actual_launch = goal.launch
        self.launch = stack.enter_context(patch.object(goal, 'launch'))
        self.store()

    def store(self):
        goal.save(self.folder, self.state, self.state['status'])

    def command(self, argv, env, agent=False):
        self.calls.append('agent' if agent else 'verification')
        self.assertEqual(env['BLOOD_THREADS'], '1')
        if self.hook:
            self.hook(self.calls[-1])
        if not agent:
            return self.verify_code, b'verification fixture'
        self.assertNotIn('bash', argv[argv.index('--tools')+1].split(','))
        message = dict(role='assistant', provider='fixture', stopReason='stop',
                       usage={'cost': {'total': 0.001}}, content=[{'type':'text', 'text':'GOAL_READY: edited'}])
        return 0, (json.dumps({'type':'message_end','message':message})+'\n{"type":"agent_settled"}\n').encode()

    def worker(self):
        goal.run_worker(self.folder, self.token)
        self.assertEqual((self.folder / 'prior-receipt').read_text(), 'retained')
        return goal.load(self.folder)

    def assert_block(self, state, kind):
        self.assertEqual(state['status'], 'blocked')
        self.assertEqual(state['memory']['kind'], kind)
        self.assertTrue(state['review_required'])
        self.assertEqual(self.plan.read_bytes(), self.original)
        self.assertNotIn('private-test-value', (self.folder / 'abc-memory.json').read_text())

    def test_host_pressure_and_reserve(self):
        data = mem.sample()
        for key, value in [('available_mib', 4096), ('psi10', {'some':5, 'full':0}),
                           ('psi10', {'some':0, 'full':1})]:
            with self.assertRaises(mem.Refused):
                mem.admit(dict(data, **{key:value}), 'blood check')

    def test_effective_ancestor_headroom(self):
        (self.parent/'memory.high').write_text(str(1024<<20))
        (self.parent/'memory.current').write_text(str(1000<<20))
        self.assertEqual(mem.sample()['headroom_mib'], 24)
        state = self.worker()
        self.assert_block(state, 'refused')
        self.assertEqual((state['steps'], state['spent_micro'], self.calls), (4,777,[]))

    def test_expensive_verifier_refused_before_agent(self):
        self.state['verify'] = ['/some/path/blood', 'test']
        self.store()
        state = self.worker()
        self.assert_block(state, 'refused')
        self.assertIn('blood check', state['reason'])
        self.assertEqual(self.calls, [])

    def test_rechecks_before_verification(self):
        self.hook = lambda _: (self.group/'memory.current').write_text(str(3040<<20))
        self.assert_block(self.worker(), 'refused')
        self.assertEqual(self.calls, ['agent'])

    def test_oom_during_agent_even_if_agent_succeeds(self):
        self.hook = lambda _: (self.group/'memory.events').write_text('oom 1\noom_kill 1\n')
        state = self.worker()
        self.assert_block(state, 'oom')
        self.assertEqual(state['memory']['phase'], 'agent')
        self.assertEqual(state['spent_micro'], 1777)
        self.worker()
        self.assertEqual(self.calls, ['agent'])

    def test_verifier_oom_no_retries_status_and_review(self):
        def raise_counter(phase):
            if phase == 'verification':
                (self.group/'memory.events').write_text('oom 1\noom_kill 1\n')
        self.hook = raise_counter
        self.verify_code = 137
        state = self.worker()
        self.assert_block(state, 'oom')
        self.assertEqual(self.calls, ['agent', 'verification'])
        self.assertEqual(state['memory']['phase'], 'verification')
        for args in (['status'], ['status','--json']):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                goal.main('fake', args)
            self.assertIn('verification', out.getvalue())
            self.assertNotIn('private-test-value', out.getvalue())
        with self.assertRaises(goal.Blocked):
            goal.main('fake', ['resume'])
        self.launch.assert_not_called()
        with contextlib.redirect_stdout(io.StringIO()):
            goal.main('fake', ['resume','--reviewed'])
        self.launch.assert_called_once()

    def interrupted(self):
        self.state.update(status='verifying', summary='test', retry_verifier=False)
        goal.begin_phase(self.folder, self.state, 'verification')
        self.store()

    def test_supervisor_oom_stop_hook_before_restart(self):
        self.interrupted()
        goal.stopped(self.folder, self.token, 'oom-kill')
        self.assert_block(self.worker(), 'oom')
        self.assertEqual(self.calls, [])

    def test_no_verifier_replay_if_hook_missing(self):
        self.interrupted()
        self.assertEqual(self.worker()['status'], 'blocked')
        self.assertEqual(self.calls, [])

    def test_unrelated_crash_only_restarts_verifier(self):
        self.interrupted()
        goal.stopped(self.folder, self.token, 'signal')
        self.assertEqual(self.worker()['status'], 'completed')
        self.assertEqual(self.calls, ['verification'])

    def test_cancel_and_timeout_not_oom(self):
        for code in (-15, -9, 124, 137):
            self.verify_code = code
            self.calls.clear()
            self.store()
            state = self.worker()
            self.assertEqual(state['status'], 'blocked')
            self.assertNotIn('kind', state['memory'])
            self.assertEqual(self.calls, ['agent','verification'])

    def test_ordinary_failure_can_retry(self):
        self.verify_code = 1
        state = self.worker()
        self.assertIn('attempt limit', state['reason'])
        self.assertEqual(self.calls, ['agent', 'verification']*2)

    def test_nonzero_historical_counters_not_a_new_oom(self):
        (self.group/'memory.events').write_text('oom 4\noom_kill 3\n')
        self.assertEqual(self.worker()['status'], 'completed')
        self.assertEqual(self.plan.read_bytes(), self.original.replace(b'[ ]',b'[x]'))

    def test_wrapper_fake_compiler_lock_and_no_sibling_scope(self):
        fake = self.base / 'blood'
        fake.write_text('#!/bin/sh\necho "$BLOOD_THREADS $BLOOD_JOBS $BLOOD_WORKERS $BLOOD_QUERY_CACHE_MB" > ran\n')
        fake.chmod(0o700)
        with patch.dict(os.environ, BLOODPIE_GOAL_WORKER='1'):
            with mem.compiler_lock():
                self.assertEqual(mem.compiler(['check']), 75)
            self.assertFalse(Path('ran').exists())
            self.assertEqual(mem.compiler(['build']), 75)
            self.assertFalse(Path('ran').exists())
            self.assertEqual(mem.compiler(['check']), 0)
            self.assertEqual(Path('ran').read_text().strip(), '1 1 1 64')

    def test_path_guard_ignores_script_exit_zero(self):
        # Use a real shell and the inherited PATH, with no real compiler on it.
        binary = self.base / 'blood'
        binary.write_text('#!/bin/sh\ntouch should-not-run\n')
        binary.chmod(0o700)
        marker = self.folder / 'test.guard'
        env = mem.child_env(self.folder, marker)
        for name in ('blood', 'systemd-run'):
            marker.unlink(missing_ok=True)
            done = subprocess.run(['/bin/sh', '-c', f'{name} build private-marker || :'],
                                  env=env, capture_output=True, timeout=5)
            self.assertEqual(done.returncode, 0)
            self.assertTrue(marker.exists(), done.stderr)
            self.assertNotIn('private-marker', marker.read_text())
            self.assertFalse(Path('should-not-run').exists())

    def test_launch_preflight_never_starts_expensive_verifier(self):
        self.state.update(binary='/bin/false', verify=['blood', 'test'], seconds_left=90)
        old = (self.folder / 'state.json').read_bytes()
        with patch.object(subprocess, 'run', side_effect=AssertionError('unexpected launch')):
            with self.assertRaises(mem.Refused):
                self.actual_launch(self.folder, self.state)
        self.assertEqual((self.folder / 'state.json').read_bytes(), old)

    def test_status_legacy_journal_is_read_only(self):
        self.state.update(status='blocked', unit='bloodpie-goal-' + 'a' * 32 + '.service')
        goal.save(self.folder, self.state, 'blocked', 'Agent interrupted; review changes')
        old = (self.folder / 'state.json').read_bytes()
        result = subprocess.CompletedProcess([], 0, stdout=b"Failed with result 'oom-kill'.")
        with patch.object(subprocess, 'run', return_value=result), contextlib.redirect_stdout(io.StringIO()) as out:
            goal.main('fake', ['status'])
        self.assertIn('oom during agent', out.getvalue())
        self.assertIn('unknown', out.getvalue())
        self.assertEqual((self.folder / 'state.json').read_bytes(), old)

    def test_timeout_does_not_trigger_oom_recovery(self):
        self.interrupted()
        goal.stopped(self.folder, self.token, 'timeout')
        state = self.worker()
        self.assertEqual(state['status'], 'blocked')
        self.assertNotIn('kind', state['memory'])
        self.assertEqual(self.calls, [])

    def test_agent_crash_does_not_retry(self):
        self.state['status'] = 'running'
        goal.begin_phase(self.folder, self.state, 'agent')
        self.store()
        goal.stopped(self.folder, self.token, 'signal')
        self.assertEqual(self.worker()['status'], 'blocked')
        self.assertEqual(self.calls, [])

    def resume_fixture(self):
        self.state.update(status='blocked', review_required=True, verify=['blood', 'test'],
                          seconds_left=90, evidence={'step': 4, 'result': 'passed'})
        self.store()
        return (self.folder / 'state.json').read_bytes()

    def test_resume_preview_preserves_checkpoint_and_does_not_execute(self):
        old = self.resume_fixture()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            goal.main('/bin/false', ['resume', '--dry-run', '--verify', '/bin/false "private argument"', '--json'])
        preview = json.loads(out.getvalue())
        self.assertEqual(preview['status'], 'preview')
        self.assertTrue(preview['review_required'])
        self.assertNotIn('private argument', out.getvalue())
        self.assertEqual((self.folder / 'state.json').read_bytes(), old)
        self.launch.assert_not_called()
        self.commands.assert_not_called()

    def test_replacement_preserves_limits_billing_and_receipts(self):
        self.resume_fixture()
        with self.assertRaises(goal.Blocked):
            goal.main('/bin/false', ['resume', '--verify', '/bin/false'])
        with patch.object(goal, 'launch', self.actual_launch), patch.object(subprocess, 'run') as service:
            with contextlib.redirect_stdout(io.StringIO()):
                goal.main('/bin/false', ['resume', '--reviewed', '--verify', '/bin/false "two words"'])
            service.assert_called_once()
        state = goal.load(self.folder)
        self.assertEqual(state['verify'], ['/bin/false', 'two words'])
        self.assertEqual(state['status'], 'starting')
        for key in ('steps', 'spent_micro', 'budget_micro', 'max_steps', 'memory_mib', 'cpu_percent',
                    'evidence', 'checklist', 'model', 'attempts'):
            self.assertEqual(state[key], self.state[key])
        self.assertLessEqual(state['seconds_left'], 90)
        self.assertEqual((self.folder / 'prior-receipt').read_text(), 'retained')
        self.assertEqual(self.plan.read_bytes(), self.original)

    def test_verifier_override_never_bypasses_admission(self):
        old = self.resume_fixture()
        fake = self.base / 'blood'
        fake.touch(mode=0o700)
        for candidate in (' ', '"broken', 'does-not-exist', 'blood test', 'blood build'):
            with self.subTest(candidate=candidate), self.assertRaises((goal.Blocked, mem.Refused)):
                goal.main('/bin/false', ['resume', '--dry-run', '--verify', candidate])
        self.launch.assert_not_called()
        self.assertEqual((self.folder / 'state.json').read_bytes(), old)

    def test_resume_verifier_cannot_reset_spending_limit(self):
        self.state['spent_micro'] = self.state['budget_micro']
        old = self.resume_fixture()
        with self.assertRaisesRegex(goal.Blocked, 'limits exhausted'):
            goal.main('/bin/false', ['resume', '--dry-run', '--verify', '/bin/false'])
        self.assertEqual((self.folder / 'state.json').read_bytes(), old)

    def test_launch_failure_restores_original_verifier_and_review_gate(self):
        old = self.resume_fixture()
        with patch.object(goal, 'launch', self.actual_launch), patch.object(subprocess, 'run', side_effect=OSError()):
            with self.assertRaisesRegex(goal.Blocked, 'Cannot start'):
                goal.main('/bin/false', ['resume', '--reviewed', '--verify', '/bin/false'])
        self.assertEqual((self.folder / 'state.json').read_bytes(), old)

    def test_nested_refusal_cannot_be_swallowed(self):
        def refuse(phase):
            if phase == 'verification':
                marker = goal.marker_for(self.folder, goal.load(self.folder))
                with patch.dict(os.environ, BLOODPIE_MEMORY_RECORD=str(marker)):
                    self.assertEqual(mem.compiler(['test','private-test-value']), 75)
        self.hook = refuse
        state = self.worker()
        self.assert_block(state, 'refused')
        self.assertEqual(state['memory']['command'], 'blood test')


if __name__ == '__main__':
    unittest.main()
