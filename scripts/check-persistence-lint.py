"""Release gate for silent persistence failures, independent of legacy lint debt."""
import re
import subprocess
import sys


# During prefix recovery the first malformed record deliberately ends recovery;
# the caller reports that line number. All other write-path lint must stay clean.
TARGET = re.compile(r'\(bloodpie\.(?:session\.(?:commit|snapshot|save|load_for_update|decode_for_update|recover_prefix)|'
                    r'config\.(?:write_private|edit_auth|upsert_auth_entry_in)|'
                    r'cli\.(?:save_clone|save_repl_entries)|tuiapp\.persist_history)\)')
RULE = re.compile(r'lint\[(?:empty_catch_swallow|silent_catch)\]')


def check(output):
    failures = []
    allowed = 1
    for line in output.splitlines():
        if not RULE.search(line) or not TARGET.search(line):
            continue
        if allowed and '(bloodpie.session.recover_prefix)' in line and 'lint[silent_catch]' in line:
            allowed -= 1
            continue
        failures.append(line)
    return failures


if __name__ == '__main__':
    result = subprocess.run(['blood', 'lint'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode and (result.returncode != 1 or 'warning lint[' not in result.stdout
                              or 'error:' in result.stdout or 'rejected ' in result.stdout):
        sys.exit(result.stdout[-2000:] or 'Could not run blood lint')
    failures = check(result.stdout)
    if failures:
        sys.exit('\n'.join(failures))
    print('No new silent persistence catches in guarded functions')
