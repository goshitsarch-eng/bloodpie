"""Small reproducible Linux fixture. Measures whole CLI turns and stamp-through-atomic-commit latency.
Bytes are logical AtomicFile payloads, not physical block or journal writes."""
import json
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
    # A valid noncanonical prefix without a final newline must remain intact
    # and reopen cleanly, even across consecutive default-mode saves.
    original = b'\r\n'.join(json.dumps(row).encode() for row in rows)
    path.write_bytes(original)
    for prompt in ('first', 'second'):
        run('--session', path, '-p', prompt)
        updated = path.read_bytes()
        assert updated.startswith(original.rstrip(b'\n') + b'\n')
        assert len(updated.splitlines()) == len(original.splitlines()) + 2
        original = updated

    for size in (100, 1000):
        lines = [json.dumps(r) for r in rows[:-2]]
        parent = rows[-3]['id']
        for n in range(size * 2):
            record = dict(rows[-2 + n % 2], id=f'item-{n}', parentId=parent)
            lines.append(json.dumps(record))
            parent = record['id']
        data = '\n'.join(lines) + '\n'
        # Normalize fixture formatting with the original full serializer so
        # both paths start from the same native snapshot and rewrite equal bytes.
        path.write_text(data)
        env['BLOODPIE_PROFILE_SAVE'] = 'full'
        run('--session', path, '-p', 'normalize')
        prefix = b''.join(path.read_bytes().splitlines(keepends=True)[:len(lines)])
        samples = {'full': [], 'tail': []}
        for i in range(20):
            for mode in (samples if i % 2 else reversed(samples)):
                path.write_bytes(prefix)
                env['BLOODPIE_PROFILE_SAVE'] = mode
                start = time.perf_counter_ns()
                result = subprocess.run([binary, '--offline', '--session', path, '-p', 'benchmark'],
                                        env=env, cwd=root, capture_output=True, check=True, timeout=20)
                turn_ns = time.perf_counter_ns() - start
                metric, = [line for line in result.stderr.splitlines() if line.startswith(b'session_save ')]
                save_ns, written, encoded = map(int, metric.split()[1:])
                snapshot = path.read_bytes()
                assert written == len(snapshot) and snapshot.startswith(prefix)
                delta = snapshot[len(prefix):]
                assert len(delta.splitlines()) == 2 and b'benchmark' in delta
                assert encoded == (len(lines) + 2 if mode == 'full' else 2)
                samples[mode].append((turn_ns, save_ns, written, len(delta), encoded))
        for mode, values in samples.items():
            turns, saves, written, growth, encoded = zip(*values)
            print(size, 'turns:', mode, 'n', len(values),
                  'turn median/p95 ms', latency(turns), 'save median/p95 ms', latency(saves),
                  'bytes rewritten', statistics.median_low(written), 'including prior bytes', len(prefix),
                  'new bytes', statistics.median_low(growth), 'records encoded', encoded[0],
                  'peak child KiB so far', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)


def latency(ns):
    return f'{statistics.median(ns)/1e6:.3f}/{sorted(ns)[(95*len(ns)-1)//100]/1e6:.3f}'


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as home:
        measure(Path(sys.argv[1]).resolve(), Path(home))
