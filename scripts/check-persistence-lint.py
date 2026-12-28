"""Release ratchet for swallowed errors, including newly added writers."""
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RULE = re.compile(r'lint\[(empty_catch_swallow|silent_catch)\]')
OWNER = re.compile(r'\(bloodpie\.([^)]+)\)')
# Blood does not diagnose discarded Result values as catches.
DISCARD = re.compile(
    r'\blet\s+_\w*\s*=\s*try\s+(?:std\.sys\.(?:write_text|Fs\.(?:write|remove|rename|make_dir_all))'
    r'|bloodpie\.\w+\.(?:save\w*|commit\w*|persist\w*|write_private|set_trust|edit_auth|upsert_auth\w*))\s*\(')


def limits():
    counts = Counter()
    for row in (ROOT / 'scripts/persistence-lint.baseline').read_text().splitlines():
        if row and not row.startswith('#'):
            empty, silent, owner = row.split(maxsplit=2)
            counts[owner, 'empty_catch_swallow'] = int(empty)
            counts[owner, 'silent_catch'] = int(silent)
    return counts


def check(output):
    # Never trade a removed catch in one function or rule for another.
    remaining = limits()
    failures = []
    for line in output.splitlines():
        rule = RULE.search(line)
        if not rule:
            continue
        owner = OWNER.search(line, rule.end())
        if not owner:
            failures.append(line)
            continue
        key = owner[1], rule[1]
        remaining[key] -= 1
        if remaining[key] < 0:
            failures.append(line)
    return failures


# Non-authoritative caches, opt-in telemetry, and temporary signing files.
BEST_EFFORT = {
    'catalog.blood': {'let _w = try std.sys.write_text(cache, text.clone())'},
    'telemetry.blood': {r'let _w = try std.sys.write_text(path, "${prior}$payload\n")'},
    'oauth.blood': {f'let _{var} = try std.sys.Fs.remove({name}_path)'
                    for var, name in [('rm', 'key'), ('a', 'key'), ('b', 'in'), ('c', 'sig')]},
    'vertex.blood': {f'let _{var} = try std.sys.Fs.remove({name}_path)'
                     for var, name in zip('abc', ['key', 'in', 'sig'])} | {
        f'let _{var} = try std.sys.Fs.remove(".bloodpie-test-{name}")'
        for var, name in zip('abcd', ['key.pem', 'pub.pem', 'input', 'sig'])},
}


def discarded(path):
    source = path.read_text()
    remaining = BEST_EFFORT.get(path.name, set()).copy()
    for match in DISCARD.finditer(source):
        line = source.count('\n', 0, match.start()) + 1
        statement = source.splitlines()[line - 1].strip()
        if statement in remaining:
            remaining.remove(statement)
        else:
            yield f'{path.name}:{line}: discarded persistence result: {statement}'


if __name__ == '__main__':
    result = subprocess.run(['blood', 'lint'], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode and (result.returncode != 1 or 'warning lint[' not in result.stdout
                              or 'error:' in result.stdout or 'rejected ' in result.stdout):
        sys.exit(result.stdout[-2000:] or 'Could not run blood lint')
    failures = check(result.stdout)
    for path in sorted(ROOT.glob('*.blood')):
        failures.extend(discarded(path))
    if failures:
        sys.exit('\n'.join(failures))
    print('No new swallowed errors or discarded persistence results')
