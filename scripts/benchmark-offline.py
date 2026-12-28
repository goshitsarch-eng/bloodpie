"""Small reproducible Linux fixture. Measures whole CLI turns, not just disk latency."""
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
import time


def measure(binary, root):
    env = dict(HOME=str(root), PWD=str(root), PATH='/usr/bin:/bin', PI_OFFLINE='1', BLOODPIE_HTTP='0')

    def run(*args):
        return subprocess.run([binary, '--offline', *args], env=env, cwd=root,
                              capture_output=True, check=True, timeout=20).stdout

    for name, prompt in [('text', 'tool:read big.txt'), ('image', 'tool:read big.png'),
                         ('search', 'tool:call grep {"pattern":"xyz","path":"big.txt"}')]:
        with (root / ('big.png' if name == 'image' else 'big.txt')).open('wb') as out:
            out.truncate(64 << 20)
        start = time.perf_counter()
        output = run('--no-session', '--tools', '+grep', '-p', prompt)
        assert b'tool not enabled' not in output, output[:120]
        print(name, '64 MiB sparse, ms', round(1000 * (time.perf_counter() - start), 2),
              'output bytes', len(output), 'peak child KiB so far', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)

    path = root / 'fixture.jsonl'
    run('--session', path, '-p', 'seed')
    rows = list(map(json.loads, path.read_text().splitlines()))
    for size in (100, 1000):
        lines = [json.dumps(r) for r in rows[:-2]]
        parent = rows[-3]['id']
        for n in range(size * 2):
            record = dict(rows[-2 + n % 2], id=f'item-{n}', parentId=parent)
            lines.append(json.dumps(record))
            parent = record['id']
        data = '\n'.join(lines) + '\n'
        elapsed = []
        for _ in range(7):
            path.write_text(data)
            start = time.perf_counter()
            run('--session', path, '-p', 'benchmark')
            elapsed.append(1000 * (time.perf_counter() - start))
        print(size, 'turns: median ms', round(statistics.median(elapsed), 2),
              'max ms', round(max(elapsed), 2), 'snapshot bytes', path.stat().st_size,
              'peak child KiB so far', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as home:
        measure(Path(sys.argv[1]).resolve(), Path(home))
