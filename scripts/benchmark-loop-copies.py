"""P2-06: python3 scripts/benchmark-loop-copies.py BEFORE AFTER

Use native binaries built with the same settings and catalog. Timings include
startup and output. Alternate order after warmup and check every result.
"""
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time


def compare(root, binaries, name, args, validate, *, status=0):
    env = dict(HOME=str(root), PWD=str(root), PATH='/usr/bin:/bin',
               PI_OFFLINE='1', BLOODPIE_HTTP='0')
    samples = [[], []]
    expected = None
    for pair in range(21):
        for side in ((1, 0) if pair % 2 else (0, 1)):
            cmd = [binaries[side], '--echo', *args]
            start = time.perf_counter_ns()
            result = subprocess.run(cmd, cwd=root, env=env, timeout=20,
                                    capture_output=True, stdin=subprocess.DEVNULL)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            if result.returncode != status or (status and result.stdout):
                raise ValueError(f'{name}: unexpected exit/output from {cmd[0]}: {result}')
            output = result.stderr if status else result.stdout
            if expected is None:
                expected = output
            if output != expected or not validate(output):
                raise ValueError(f'{name}: incorrect or inconsistent output from {cmd[0]}')
            if pair:
                samples[side].append(elapsed)
    before, after = map(median, samples)
    print(f'{name}: 20 pairs, before/after median ms {before:.3f}/{after:.3f} '
          f'({100 * (after / before - 1):+.1f}%), p95 ms '
          f'{sorted(samples[0])[18]:.3f}/{sorted(samples[1])[18]:.3f}')
    return expected


def main(root, binaries):
    catalog = compare(root, binaries, 'ranked catalog', ['--list-models'],
                      lambda out: out.startswith(b'provider'))
    # Exercise all three substring checks per row without timing terminal I/O.
    query = 'absent-model-' + 'x' * 128
    compare(root, binaries, f'filter {len(catalog.splitlines())} rows',
            ['--list-models', query],
            lambda out: out == f'No models matching "{query}"\n'.encode())
    # Unlike --list-models, a missing RPC model traverses all resolution
    # tiers, then exits before session startup. For N rows the old miss
    # performed N splits, N final-component copies and 4N pattern clones;
    # the new scan builds one suffix and borrows the pattern throughout.
    compare(root, binaries, f'resolve miss {len(catalog.splitlines())} rows',
            ['--mode', 'rpc', '--no-session', '--model', query],
            lambda err: err.strip() == f'Unknown model {query}'.encode(), status=1)
    compare(root, binaries, 'partial match', ['--list-models', 'gpt'],
            lambda out: b'gpt' in out and len(out) < len(catalog))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    binaries = [Path(arg).resolve(strict=True) for arg in sys.argv[1:]]
    if binaries[0].samefile(binaries[1]):
        sys.exit('Supply distinct before and after binaries')
    with tempfile.TemporaryDirectory() as home:
        main(Path(home), binaries)
