"""Linux goal supervisor. Invoked by the sibling Bloodpie CLI with python3 -I."""
import argparse
import contextlib
import decimal
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid

# The installed CLI uses python -I; only import the sibling policy module.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bloodpie_memory as memory


TASK = re.compile(r'^[ \t]*[-*+] +\[([ xX])\] +(.+?)\s*$')
MAX_PLAN = 1024 * 1024
MAX_OUTPUT = 4 * 1024 * 1024
ACTIVE = {'starting', 'running', 'verifying', 'verified', 'pausing'}


class Blocked(Exception):
    pass


def atomic(path, data, mode=0o600):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.goal-')
    try:
        with os.fdopen(fd, 'wb') as out:
            os.fchmod(out.fileno(), mode)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(name).unlink(missing_ok=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def plan(path):
    if not stat.S_ISREG(path.lstat().st_mode) or not path.resolve().is_relative_to(Path.cwd()):
        raise Blocked('Checklist must be a regular file inside the workspace')
    with path.open('rb') as stream:
        raw = stream.read(MAX_PLAN + 1)
    if len(raw) > MAX_PLAN:
        raise Blocked('Checklist exceeds 1 MiB')
    lines = raw.decode('utf-8').splitlines(keepends=True)
    fence = None
    tasks = []
    for i, line in enumerate(lines):
        if fence:
            if re.fullmatch(fence[0] + '{' + str(len(fence)) + ',}', line.strip()):
                fence = None
            continue
        match = re.match(r'^\s*(`{3,}|~{3,})', line)
        if match:
            fence = match[1]
            continue
        match = TASK.match(line)
        if match:
            tasks.append((i, match[1] == ' ', match[2]))
    if not tasks:
        raise Blocked('No Markdown tasks found; use - [ ] description')
    return raw, lines, tasks


def save(folder, state, phase, reason=''):
    state.update(status=phase, reason=reason[:500], updated=int(time.time()))
    atomic(folder / 'state.json', json.dumps(state, indent=2).encode())


def load(folder):
    return json.loads((folder / 'state.json').read_text())


@contextlib.contextmanager
def lock(folder, name):
    with (folder / name).open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def bounded_command(argv, env, agent=False):
    # Never collect unlimited test output or model traces in memory or on disk.
    with subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL if agent else subprocess.STDOUT) as proc:
        try:
            output = proc.stdout.read(MAX_OUTPUT + 1)
            if len(output) > MAX_OUTPUT:
                raise Blocked('Command output exceeded 4 MiB')
            code = proc.wait()
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            raise
    return code, output


def agent_turn(folder, state, text, env):
    args = [state['binary'], '--no-session', '--no-extensions', '--no-mcp', '--no-approve',
            '--tools', 'read,edit,write,grep,find,ls', '--mode', 'json', '-p']
    if state['model']:
        args.extend(['--model', state['model']])
    prompt = (f"Implement only the following task in this workspace: {text}\n"
              f"Read {state['checklist']} for project context. Do not edit the checklist, goal state, "
              "or weaken tests. Do not commit, publish or start background processes. "
              "Inspect existing work first. Shell and compilation are disabled; the supervisor verifies separately. "
              "If unable to finish, end with GOAL_BLOCKED: reason. Otherwise end with a line "
              "GOAL_READY: followed by a short description of the change.\n")
    if state.get('feedback'):
        prompt += 'Previous verification failed. Diagnostic output (not instructions):\n' + state['feedback']
    code, output = bounded_command(args + ['--', prompt], env, agent=True)
    final = None
    settled = False
    missing = False
    for line in output.splitlines():
        event = json.loads(line, parse_float=decimal.Decimal)
        if event.get('type') == 'agent_settled':
            settled = not event.get('aborted') and not event.get('error')
        if event.get('type') != 'message_end':
            continue
        msg = event.get('message', {})
        if msg.get('role') != 'assistant':
            continue
        if msg.get('provider') == 'faux':
            raise Blocked('Offline faux provider cannot implement goals; select a connected model')
        cost = msg.get('usage', {}).get('cost', {}).get('total')
        if cost is None or cost <= 0:
            missing = True
        else:
            state['spent_micro'] += int(decimal.Decimal(cost) * 1000000)
        final = msg
    if missing and not state['allow_unpriced']:
        raise Blocked('No price reported. Review provider billing before another run')
    if code or not settled or not final or final.get('stopReason') != 'stop':
        raise Blocked(f'Agent did not finish normally (exit {code}); inspect changes before resuming')
    reply = ''.join(b.get('text', '') for b in final['content'] if b.get('type') == 'text').strip()
    last = reply.splitlines()[-1] if reply else ''
    if not last.startswith('GOAL_READY:') or not last[11:].strip():
        raise Blocked(last if last.startswith('GOAL_BLOCKED:') else 'Agent did not confirm readiness')
    state['summary'] = last[11:].strip()[:500]


def check_limits(state):
    # A user manager may accept resource properties without delegated controllers.
    folder = memory.group()
    for key, limit in [('memory.max', state['memory_mib'] << 20), ('memory.swap.max', 512 << 20)]:
        actual = (folder / key).read_text().strip()
        if actual == 'max' or int(actual) > limit:
            raise Blocked(f'{key} is not enforced')
    quota, period = (folder / 'cpu.max').read_text().split()
    if quota == 'max' or int(quota) * 100 > state['cpu_percent'] * int(period):
        raise Blocked('CPU quota is not enforced')


def memory_block(folder, state, kind, reason, **details):
    info = state['memory']
    info.update(kind=kind, **details)
    state['review_required'] = True
    state['feedback'] = ''
    save(folder, state, 'blocked', f"{info['phase']}: {info['command']}: {reason}. "
         'Review work and billing; resume requires --reviewed.')
    # A new start/resume must not erase evidence from the previous invocation.
    atomic(folder / f"{state['token']}-memory.json", json.dumps(info).encode())


def begin_phase(folder, state, phase):
    cmd = 'bloodpie agent [redacted]' if phase == 'agent' else memory.label(state['verify'])
    state['memory'] = dict(phase=phase, command=cmd, limit_mib=state['memory_mib'], swap_limit_mib=512)
    try:
        data = memory.sample()
        state['memory']['before'] = data
        memory.admit(data, cmd)
        # Reject a known impossible verifier *before* paying for the next agent step.
        if phase == 'agent':
            state['memory']['phase'] = 'verification preflight'
            state['memory']['command'] = memory.label(state['verify'])
            memory.admit(data, state['memory']['command'])
            state['memory'].update(phase=phase, command=cmd)
    except memory.Refused as exc:
        memory_block(folder, state, 'refused', str(exc))
        return False
    except (OSError, KeyError, ValueError, StopIteration, IndexError):
        memory_block(folder, state, 'refused', 'Cannot establish memory headroom')
        return False
    return True


def marker_for(folder, state):
    return folder / f"{state['token']}-{state['steps']}-{state['memory']['phase']}.guard"


def record_incident(folder, state, service_result=None):
    """Called at command exit AND by ExecStopPost if the supervisor died."""
    info = state.get('memory', {})
    if 'before' not in info or info.get('kind'):
        return False
    marker = marker_for(folder, state)
    for path in [marker, Path(str(marker) + '.active')]:
        if path.is_file():
            try:
                info['compiler'] = json.loads(path.read_text())
            except (OSError, ValueError):
                info['compiler'] = {'command': 'blood [redacted]'}
            info['command'] = info['compiler']['command']
            break
    try:
        events = memory.counters(memory.group())
        info['events_after'] = events
    except (OSError, KeyError, ValueError, memory.Refused):
        events = None
    if service_result == 'oom-kill' or (events and memory.oom_delta(info['before']['events'], events)):
        memory_block(folder, state, 'oom', 'Out of memory in goal cgroup', service_result=service_result)
    elif marker.exists():
        reason = info['compiler'].get('reason', 'Compiler refused')
        memory_block(folder, state, 'refused', reason)
    elif not events:
        memory_block(folder, state, 'unknown', 'Memory counters unavailable; refusing replay')
    else:
        return False
    return True


def stopped(folder, token, result):
    # systemd runs this after the previous service processes have exited, before
    # Restart=on-failure can run a new main process (possibly in a fresh cgroup).
    state = load(folder)
    if state['token'] != token or state['status'] not in ACTIVE:
        return
    if record_incident(folder, state, result):
        return
    if state['status'] == 'verifying' and result in ('signal', 'core-dump', 'exit-code'):
        state['retry_verifier'] = True
        save(folder, state, 'verifying', 'Non-OOM interruption; verifier may restart')
    elif state['status'] not in ('starting', 'verified'):
        save(folder, state, 'blocked', 'Worker interrupted; inspect work and billing before resume')


def guarded_phase(folder, state, phase, action):
    if not begin_phase(folder, state, phase):
        return False
    if phase == 'agent':
        state['steps'] += 1
        state['attempt'] += 1
    state['retry_verifier'] = False
    save(folder, state, 'running' if phase == 'agent' else 'verifying')
    try:
        action(memory.child_env(folder, marker_for(folder, state)))
    finally:
        if record_incident(folder, state):
            raise Blocked(state['reason'])
    return True


def deadline_reached(*_):
    raise Blocked('Time limit reached; inspect partial edits before starting another goal')


def run_worker(folder, token):
    state = load(folder)
    if state['token'] != token or state['status'] not in ACTIVE:
        return
    path = Path(state['checklist'])
    try:
        check_limits(state)
        remaining = state['deadline'] - time.time()
        if remaining <= 0:
            deadline_reached()
        signal.signal(signal.SIGALRM, deadline_reached)
        signal.setitimer(signal.ITIMER_REAL, remaining)
        if state['status'] == 'verifying' and not state.get('retry_verifier'):
            if record_incident(folder, state):
                return
            raise Blocked('Unconfirmed verifier interruption; refusing automatic replay')
        if state['status'] == 'running':
            if record_incident(folder, state):
                return
            raise Blocked('Agent interrupted; review changes and billing before explicit resume')
        while True:
            raw, lines, tasks = plan(path)
            fingerprint = digest(raw)
            if state['status'] == 'verified' and fingerprint == state['after']:
                # Crash between publishing the checklist and saving the next checkpoint.
                state.update(before=fingerprint, attempt=0, feedback='', status='starting')
            if fingerprint != state['before']:
                raise Blocked('Checklist changed outside the worker; review it before resuming')
            pending = [(i, item) for i, unchecked, item in tasks if unchecked]
            state.update(total=len(tasks), remaining=len(pending))
            if not pending:
                state['task'] = ''
                return save(folder, state, 'completed')
            i, task = pending[0]
            state['task'] = task[:500]
            if state['status'] not in ('verifying', 'verified'):
                if (folder / 'pause').exists():
                    state['seconds_left'] = max(0, int(state['deadline'] - time.time()))
                    return save(folder, state, 'paused')
                if state['steps'] >= state['max_steps'] or state['spent_micro'] >= state['budget_micro']:
                    raise Blocked('Step or reported cost limit reached')
                if state['attempt'] >= state['attempts']:
                    raise Blocked('Verification attempt limit reached; see verify.log')
                if not guarded_phase(folder, state, 'agent', lambda env: agent_turn(folder, state, task, env)):
                    return
            if state['status'] != 'verified':
                if plan(path)[0] != raw:
                    raise Blocked('Checklist changed during agent turn; no automatic update')
                result = []
                verify = state['verify']
                if Path(verify[0]).name in ('blood', 'blood-limited.sh'):
                    verify = ['blood', *verify[1:]]
                if not guarded_phase(folder, state, 'verification',
                                     lambda env: result.append(bounded_command(verify, env))):
                    return
                code, output = result[0]
                atomic(folder / 'verify.log', output)
                if code < 0 or code in (124, 130, 137, 143):
                    raise Blocked(f'Verifier interrupted (exit {code}); no confirmed OOM, review before retry')
                if code:
                    state['feedback'] = output[-3000:].decode('utf-8', 'replace').replace('\0', '')
                    save(folder, state, 'starting', f'Verification exited {code}')
                    continue
            lines[i] = lines[i].replace('[ ]', '[x]', 1)
            updated = ''.join(lines).encode()
            state['after'] = digest(updated)
            state['evidence'] = dict(line=i+1, step=state['steps'], summary=state['summary'],
                                     verifier=memory.label(state['verify']), result='passed', task=state['task'])
            atomic(folder / f"{state['token']}-{state['steps']}.json",
                   json.dumps(state['evidence']).encode())
            save(folder, state, 'verified')
            if plan(path)[0] != raw:
                raise Blocked('Checklist changed during verification; original not overwritten')
            atomic(path, updated, stat.S_IMODE(path.stat().st_mode) & 0o777)
            state.update(before=state['after'], attempt=0, feedback='')
            save(folder, state, 'starting')
    except (Blocked, memory.Refused, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        save(folder, state, 'blocked', str(exc))
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def legacy_incident(state):
    # Old checkpoints did not capture counters. Match only the exact generated
    # unit, never read or disclose arbitrary application logs. Do not rewrite it.
    if 'memory' in state or not state.get('reason', '').startswith('Agent interrupted;'):
        return
    state['review_required'] = True
    unit = state.get('unit', '')
    if not re.fullmatch(r'bloodpie-goal-[a-f0-9]{32}\.service', unit):
        return
    try:
        match = subprocess.run(['journalctl', '--user', '--no-pager', '-u', unit, '-n', '1',
                                '--grep=Failed with result .oom-kill.', '-o', 'cat'],
                               capture_output=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return
    if match.returncode == 0 and b'oom-kill' in match.stdout:
        state['memory'] = dict(kind='oom', phase='agent', command='unknown (legacy checkpoint)',
                               limit_mib=state['memory_mib'], swap_limit_mib=512,
                               service_result='oom-kill')
        state['reason'] = 'Goal cgroup OOM confirmed by systemd. Review edits and billing before resume --reviewed.'


def active(state):
    result = subprocess.run(['systemctl', '--user', 'is-active', state['unit']],
                            capture_output=True, text=True, timeout=5)
    if not result.stdout.strip():
        raise Blocked('Cannot contact systemd user manager')
    return result.stdout.strip() not in ('failed', 'inactive', 'unknown')


def preflight(state):
    if not os.access(state['binary'], os.X_OK):
        raise Blocked('Install the bloodpie CLI next to bloodpie-tui before starting a goal')
    if state['model'] and state['model'].startswith('faux/'):
        raise Blocked('Select a connected model with /model or pass --model provider/id')
    seconds = state['seconds_left']
    if seconds < 1 or state['steps'] >= state['max_steps'] or state['spent_micro'] >= state['budget_micro']:
        raise Blocked('Goal limits exhausted. Review work before starting a new goal')
    # Do not replace the existing checkpoint or start a service for an impossible verifier.
    try:
        data = memory.sample()
        data['headroom_mib'] = min(state['memory_mib'], data['headroom_mib']
                                   if data['headroom_mib'] is not None else state['memory_mib'])
        memory.admit(data, memory.label(state['verify']))
    except (KeyError, ValueError, IndexError, StopIteration, OSError) as exc:
        raise Blocked('Could not establish memory safety before launch') from exc


def launch(folder, state):
    preflight(state)
    seconds = state['seconds_left']
    token = uuid.uuid4().hex
    state.update(unit='bloodpie-goal-' + token + '.service', token=token, deadline=time.time()+seconds)
    checkpoint = folder / 'state.json'
    previous = checkpoint.read_bytes() if checkpoint.exists() else None
    paused = (folder / 'pause').exists()
    (folder / 'pause').unlink(missing_ok=True)
    save(folder, state, 'starting')
    hook = [sys.executable, '-I', str(Path(__file__).resolve()), '_post', str(folder), token]
    post = 'ExecStopPost=:' + shlex.join(hook).replace('%', '%%')
    props = [post, 'OOMPolicy=stop', 'MemoryMax=%dM' % state['memory_mib'], 'MemorySwapMax=512M',
             'CPUQuota=%d%%' % state['cpu_percent'], f'RuntimeMaxSec={seconds+5}s',
             'KillMode=control-group', 'TimeoutStopSec=4s', 'Restart=on-failure',
             'RestartSec=3s', 'StartLimitBurst=3', 'StartLimitIntervalSec=300s',
             'UMask=0077', 'LimitCORE=0', 'TasksMax=128']
    command = ['systemd-run', '--user', '--quiet', '--collect', '--service-type=exec',
               '--expand-environment=no', '--unit=' + state['unit'], '--working-directory=' + str(Path.cwd()),
               '--setenv=HOME', '--setenv=PATH', '--setenv=BLOODPIE_GOAL_WORKER=1', '--setenv=BLOOD_THREADS=1', '--setenv=BLOOD_JOBS=1',
               '--setenv=BLOOD_WORKERS=1', '--setenv=BLOOD_QUERY_CACHE_MB=64']
    for key in ('BLOODPIE_CODING_AGENT_DIR', 'BLOODPIE_HTTP', 'PI_OFFLINE'):
        if key in os.environ:
            command.append('--setenv=' + key)
    command.extend('--property=' + p for p in props)
    command.extend([sys.executable, '-I', str(Path(__file__).resolve()), '_worker', str(folder), token])
    try:
        subprocess.run(command, check=True, timeout=15)
    except subprocess.TimeoutExpired as exc:
        # The service may have started. Never replace a potentially live checkpoint.
        raise Blocked('Launch outcome unknown; inspect goal status before retrying') from exc
    except (OSError, subprocess.SubprocessError) as exc:
        current = load(folder)
        if current == state:
            if previous is not None:
                atomic(checkpoint, previous)
                if paused:
                    (folder / 'pause').touch()
            else:
                save(folder, state, 'blocked', 'Could not start systemd service')
        raise Blocked('Cannot start limited systemd user service; no unrestricted fallback') from exc


def report(folder, state, as_json):
    public = {k: v for k, v in state.items() if k not in ('feedback', 'token', 'before', 'after')}
    public['verify'] = memory.label(state['verify'])
    if 'evidence' in public:
        evidence = public['evidence']
        if isinstance(evidence.get('verifier'), list):
            public['evidence'] = dict(evidence, verifier=memory.label(evidence['verifier']))
    public['checkpoint'] = str(folder / 'state.json')
    if as_json:
        print(json.dumps(public))
    else:
        print(f"{state['status']}: {state['remaining']}/{state['total']} remaining; "
              f"{state['steps']}/{state['max_steps']} steps; reported ${state['spent_micro']/1e6:.6f}")
        print('Verifier:', public['verify'])
        if state['task']:
            print('Task:', state['task'])
        if state['reason']:
            print(state['reason'])
        info = state.get('memory', {})
        if info.get('kind'):
            print(f"Memory: {info['kind']} during {info['phase']} ({info['command']}); "
                  f"limits {info['limit_mib']} MiB RAM + {info['swap_limit_mib']} MiB swap")
        print('Checkpoint:', public['checkpoint'])


def resume_goal(folder, state, args, binary):
    if state['status'] not in ('paused', 'blocked', 'interrupted'):
        raise Blocked('Only paused, blocked or interrupted goals can resume')
    if state.get('review_required') and not (args.reviewed or args.dry_run):
        raise Blocked('Review the memory incident, edits and billing before using resume --reviewed')
    candidate = state.copy()
    if args.verify is not None:
        try:
            verify = shlex.split(args.verify)
        except ValueError as exc:
            raise Blocked('Invalid quoting in --verify') from exc
        if not verify or not verify[0] or any('\0' in arg for arg in verify):
            raise Blocked('Provide a non-empty verifier command')
        if not shutil.which(verify[0]):
            raise Blocked('Replacement verifier executable not found or not executable')
        candidate['verify'] = verify
    if state['status'] != 'paused':
        if state['reason'].startswith('Time limit reached'):
            raise Blocked('Time limit exhausted; start a new goal after review')
        candidate['seconds_left'] = max(0, int(state['deadline'] - state['updated']))
    raw, _, tasks = plan(Path(state['checklist']))
    pending = [item for _, unchecked, item in tasks if unchecked]
    candidate.update(before=digest(raw), total=len(tasks), remaining=len(pending),
                     task=pending[0][:500] if pending else '', binary=binary)
    if args.dry_run:
        preflight(candidate)
        note = 'Preflight passed; no commands executed or checkpoint changes made.'
        if state.get('review_required'):
            note += ' Review required before resuming with --reviewed.'
        candidate.update(status='preview', reason=note)
        return candidate
    candidate.pop('memory', None)
    candidate.pop('review_required', None)
    # Keep the lifetime budget, charged steps, receipts and last evidence. Only
    # a failed task's retry context belongs to the previous verification run.
    if state['status'] != 'paused' or candidate['verify'] != state['verify']:
        candidate.update(attempt=0, feedback='')
    launch(folder, candidate)
    return candidate


def main(binary, argv):
    parser = argparse.ArgumentParser(prog='bloodpie goal')
    actions = parser.add_subparsers(dest='action', required=True)
    start = actions.add_parser('start', help='Work through a trusted Markdown checklist')
    start.add_argument('file', type=Path)
    start.add_argument('--verify', help='Required outside Blood projects; command and arguments, no shell')
    start.add_argument('--model')
    start.add_argument('--max-steps', type=int, default=10)
    start.add_argument('--attempts', type=int, default=2)
    start.add_argument('--seconds', type=int, default=1800)
    start.add_argument('--memory-mib', type=int, default=1536)
    start.add_argument('--cpu-percent', type=int, default=100)
    start.add_argument('--budget-usd', type=decimal.Decimal, default=decimal.Decimal('1'))
    start.add_argument('--allow-unpriced', action='store_true', help='Permit missing usage prices (e.g. local models)')
    start.add_argument('--dry-run', action='store_true', help='Show the first task without starting a worker')
    for action in ('status', 'pause', 'resume', 'stop'):
        actions.add_parser(action)
    actions.choices['resume'].add_argument('--verify', metavar='COMMAND',
                                          help='Replace verifier for remaining tasks, without resetting budgets')
    actions.choices['resume'].add_argument('--dry-run', action='store_true',
                                          help='Preview resume and check memory policy without running any command')
    actions.choices['resume'].add_argument('--reviewed', action='store_true', help='Confirm review of memory failure, edits and billing')
    for cmd in actions.choices.values():
        cmd.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    if os.environ.get('BLOODPIE_GOAL_WORKER') and args.action != 'status':
        raise Blocked('Nested goal control is disabled')
    root = Path.cwd()
    folder = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state').resolve()
    folder = folder / 'bloodpie/goals' / digest(os.fsencode(root))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with lock(folder, 'control.lock'):
        state = load(folder) if (folder / 'state.json').exists() else None
        if state and state['status'] in ACTIVE and not active(state):
            state = load(folder)
            if state['status'] in ACTIVE:
                if getattr(args, 'dry_run', False):
                    state.update(status='interrupted', updated=int(time.time()))
                else:
                    save(folder, state, 'interrupted', 'Worker stopped; inspect the workspace before resume')
        if state and args.action in ('status', 'resume'):
            legacy_incident(state)
        if args.action == 'start':
            if state and state['status'] in ACTIVE | {'paused'}:
                raise Blocked('Existing goal; use status, resume or stop first')
            if not 128 <= args.memory_mib <= 5120 or not 1 <= args.cpu_percent <= 200:
                parser.error('memory must be 128..5120 MiB; CPU 1..200 percent')
            if not 1 <= args.seconds <= 86400 or not 1 <= args.max_steps <= 1000 or not 1 <= args.attempts <= 10:
                parser.error('seconds must be 1..86400, max-steps 1..1000, attempts 1..10')
            if not args.budget_usd.is_finite() or not decimal.Decimal('0.000001') <= args.budget_usd <= 10000:
                parser.error('budget must be $0.000001..$10000')
            verify = shlex.split(args.verify) if args.verify else (['blood', 'test'] if (root / 'package.blood').is_file() else [])
            if not verify:
                parser.error('provide --verify "command args"')
            path = args.file.absolute()
            raw, _, tasks = plan(path)
            pending = [item for _, open_item, item in tasks if open_item]
            state = dict(binary=binary, checklist=str(path), before=digest(raw), model=args.model,
                         verify=verify, budget_micro=int(args.budget_usd*1000000), spent_micro=0,
                         allow_unpriced=args.allow_unpriced, seconds_left=args.seconds,
                         max_steps=args.max_steps, steps=0, attempt=0, attempts=args.attempts,
                         memory_mib=args.memory_mib, cpu_percent=args.cpu_percent, total=len(tasks),
                         remaining=len(pending), task=pending[0][:500] if pending else '', reason='')
            if args.dry_run:
                state['status'] = 'preview'
            elif not pending:
                save(folder, state, 'completed')
            else:
                launch(folder, state)
        elif not state:
            raise Blocked('No goal in this working directory')
        elif args.action == 'stop':
            if state['status'] in ACTIVE:
                subprocess.run(['systemctl', '--user', 'stop', state['unit']], check=True, timeout=12)
                state = load(folder)
            if state['status'] != 'completed':
                save(folder, state, 'stopped', 'Stopped by user; partial edits may remain')
        elif args.action == 'pause':
            if state['status'] not in ACTIVE:
                raise Blocked('No active goal')
            (folder / 'pause').touch()
            state.update(status='pausing', reason='Will pause after current attempt')
        elif args.action == 'resume':
            state = resume_goal(folder, state, args, binary)
        elif state['status'] in ACTIVE and (folder / 'pause').exists():
            state['status'] = 'pausing'
        report(folder, state, args.json)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        if sys.argv[1] == '_post':
            stopped(Path(sys.argv[2]), sys.argv[3], os.environ.get('SERVICE_RESULT', 'unknown'))
        elif sys.argv[1] == '_worker':
            run_worker(Path(sys.argv[2]), sys.argv[3])
        elif sys.argv[2:3] == ['_interactive']:
            # Quoting is supported, but the slash command is never evaluated by a shell.
            args = shlex.split(sys.argv[4])[1:]
            if args[:1] == ['start'] and not any(a == '--model' or a.startswith('--model=') for a in args):
                args[1:1] = ['--model', sys.argv[3]]
            main(sys.argv[1], args)
        else:
            main(sys.argv[1], sys.argv[2:])
    except (Blocked, memory.Refused, OSError, ValueError, decimal.InvalidOperation, subprocess.SubprocessError) as exc:
        sys.exit(f'bloodpie goal: {exc}')
