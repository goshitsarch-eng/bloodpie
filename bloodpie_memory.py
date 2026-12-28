"""Shared, fail-closed admission policy for Linux goals and the Blood wrapper."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

MIB = 1 << 20
ROOT = Path('/sys/fs/cgroup')
TUNING = dict(BLOOD_THREADS='1', BLOOD_JOBS='1', BLOOD_WORKERS='1', BLOOD_QUERY_CACHE_MB='64')
LIGHT = 'Use blood check for a lightweight diagnostic only; it is not native verification.'


class Refused(Exception):
    pass


def group():
    for line in Path('/proc/self/cgroup').read_text().splitlines():
        if line.startswith('0::/'):
            return ROOT / line[4:]
    raise Refused('cgroup v2 accounting unavailable')


def limit(path):
    value = path.read_text().strip()
    return None if value == 'max' else int(value)


def pressure(path):
    rows = {row.split()[0]: float(row.split()[1].split('=')[1])
            for row in path.read_text().splitlines()}
    return {'some': rows['some'], 'full': rows['full']}


def counters(folder):
    values = dict(line.split() for line in (folder / 'memory.events').read_text().splitlines())
    return {key: int(values[key]) for key in ('oom', 'oom_kill')}


def host_available():
    return next(int(row.split()[1]) // 1024 for row in Path('/proc/meminfo').read_text().splitlines()
                if row.startswith('MemAvailable:'))


def sample():
    # A child with memory.max=max can still be almost out of memory at a parent.
    here = group()
    available = host_available()
    if not here.is_relative_to(ROOT) or '..' in here.parts:
        raise Refused('Cannot resolve effective memory cgroup')
    data = {'available_mib': available, 'psi10': pressure(Path('/proc/pressure/memory')),
            'headroom_mib': None, 'swap_free_mib': None, 'events': counters(here)}
    current = here
    while current != ROOT:
        psi = pressure(current / 'memory.pressure')
        for key in psi:
            data['psi10'][key] = max(psi[key], data['psi10'][key])
        for name, key in [('memory', 'headroom_mib'), ('memory.swap', 'swap_free_mib')]:
            cap = limit(current / (name + '.max'))
            if name == 'memory':
                high = limit(current / 'memory.high')
                if high is not None:
                    cap = min(high, cap) if cap is not None else high
            if cap is not None:
                used = int((current / (name + '.current')).read_text())
                free = max(0, cap - used) // MIB
                data[key] = free if data[key] is None else min(data[key], free)
        current = current.parent
    return data


def label(argv):
    # Only fixed vocabulary can enter the diagnostic record, never paths/arguments.
    if Path(argv[0]).name == 'systemd-run':
        return 'systemd-run [redacted]'
    if Path(argv[0]).name not in ('blood', 'blood-limited.sh'):
        return 'verification command [redacted]'
    action = argv[1] if len(argv) > 1 else ''
    if action in ('check', 'lint', 'build', 'test', 'run', 'guide', '--version', '--help'):
        return 'blood ' + action
    return 'blood [redacted]'


def admit(data, command, *, worker=True):
    psi = data['psi10']
    if psi['some'] >= 5 or psi['full'] >= 1:
        raise Refused('Memory pressure too high (10-second PSI); wait for the machine to settle')
    # Never count swap as ordinary working memory. Cold native compiles have
    # needed >6 GiB combined, more than even the largest goal service can use.
    if command == 'systemd-run [redacted]':
        raise Refused('Cannot launch a separate service or scope inside a goal')
    need = 96
    if command.startswith('blood '):
        if command in ('blood check', 'blood lint'):
            need = 1024
        elif command not in ('blood --help', 'blood --version', 'blood guide'):
            if worker:
                raise Refused('Native or unclassified Blood command exceeds the safe goal envelope. ' + LIGHT)
            need = 5120
    if data['available_mib'] < 5120 + (need if worker else 5120):
        raise Refused('Insufficient host memory to retain 5 GiB for other work')
    free = data['headroom_mib']
    if free is not None and free < need:
        raise Refused(f'Insufficient effective cgroup headroom: {free} MiB free, need {need} MiB')


def oom_delta(before, after):
    return any(after[k] > before[k] for k in ('oom', 'oom_kill'))


def write_record(path, data):
    # Markers are local to the current command. A script cannot turn refusal
    # into verification success merely by swallowing the compiler exit code.
    if path:
        with tempfile.NamedTemporaryFile(dir=Path(path).parent, mode='w', delete=False) as f:
            json.dump(data, f)
        os.replace(f.name, path)


@contextlib.contextmanager
def compiler_lock():
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if not runtime:
        raise Refused('Missing XDG_RUNTIME_DIR for the per-user compiler lock')
    with (Path(runtime) / 'bloodpie-compiler.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused('Another guarded compiler is running') from None
        yield handle


def child_env(folder, marker):
    # Prepend a local guard for PATH lookups by scripts as well as direct verification.
    bindir = folder / 'guard-bin'
    bindir.mkdir(mode=0o700, exist_ok=True)
    script = '#!/bin/sh\nexec ' + shlex.join([sys.executable, '-I', str(Path(__file__).resolve())]) + ' "${0##*/}" "$@"\n'
    with tempfile.NamedTemporaryFile(dir=bindir, mode='w', delete=False) as f:
        f.write(script)
        os.fchmod(f.fileno(), 0o700)
    os.replace(f.name, bindir / 'blood')
    denied = bindir / 'systemd-run'
    if not denied.exists():
        denied.symlink_to('blood')
    return dict(os.environ, **TUNING, BLOODPIE_GOAL_WORKER='1', BLOODPIE_MEMORY_RECORD=str(marker),
                BLOODPIE_REAL_BLOOD=shutil.which('blood') or '', PATH=str(bindir) + os.pathsep + os.environ['PATH'])


def compiler(args, tool='blood'):
    marker = os.environ.get('BLOODPIE_MEMORY_RECORD')
    command = label([tool, *args])
    evidence = {'command': command}
    try:
        with compiler_lock() as handle:
            data = sample()
            evidence['memory'] = data
            worker = bool(os.environ.get('BLOODPIE_GOAL_WORKER') or marker or
                          any(p.startswith('bloodpie-goal-') for p in group().parts))
            admit(data, command, worker=worker)
            if marker and Path(marker).exists():
                raise Refused('Earlier compiler command refused; stopping')
            binary = os.environ.get('BLOODPIE_REAL_BLOOD', shutil.which('blood'))
            if not binary:
                raise Refused('Blood compiler not found')
            argv = [binary, *args]
            if not worker:
                if data['headroom_mib'] is not None or data['swap_free_mib'] is not None:
                    raise Refused('Not creating a sibling scope from a memory-limited parent')
                argv = ['systemd-run', '--user', '--scope', '-p', 'MemoryMax=5G', '-p',
                        'MemorySwapMax=2G', '-p', 'CPUQuota=180%', *argv]
            if marker:
                write_record(marker + '.active', evidence)
            result = subprocess.run(argv, env=dict(os.environ, **TUNING), pass_fds=(handle.fileno(),))
            if marker:
                if not oom_delta(data['events'], counters(group())):
                    Path(marker + '.active').unlink(missing_ok=True)
            return result.returncode if result.returncode >= 0 else 128 - result.returncode
    except (OSError, Refused, ValueError, KeyError, StopIteration, IndexError) as exc:
        evidence['reason'] = str(exc) if isinstance(exc, Refused) else 'Cannot establish compiler memory safety'
        write_record(marker, evidence)
        print('Blood refused:', evidence['reason'], file=sys.stderr)
        return 75


if __name__ == '__main__':
    sys.exit(compiler(sys.argv[2:], sys.argv[1]))
