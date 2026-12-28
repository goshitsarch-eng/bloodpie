from pathlib import Path
import runpy
import tempfile
import unittest

lint = runpy.run_path(str(Path(__file__).with_name('check-persistence-lint.py')))
check = lint['check']


class PersistenceLint(unittest.TestCase):
    def test_new_and_existing_writers(self):
        for owner in ('session.commit_tail', 'session.commit_text', 'config.save_settings',
                      'cli.save_clone', 'tuiapp.persist_history', 'new_module.writer'):
            for rule in ('empty_catch_swallow', 'silent_catch'):
                line = f'example.blood:12:1: warning lint[{rule}] (bloodpie.{owner}): swallowed'
                self.assertEqual(check(line), [line])

    def test_recovery_exception_is_bounded_and_rule_specific(self):
        line = 'warning lint[silent_catch] (bloodpie.session.recover_prefix): stop'
        self.assertEqual(check(line), [])
        self.assertEqual(check(line + '\n' + line), [line])
        self.assertTrue(check(line.replace('silent_catch', 'empty_catch_swallow')))
        self.assertFalse(check('warning lint[clone_in_loop] (bloodpie.session.commit)'))

    def test_discarded_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'new.blood'
            path.write_text('let _saved = try\n bloodpie.config.save_settings(home, cfg)\n'
                            'let _ = try std.sys.write_text(path, data)\n'
                            'std.sys.write_text(path, data)?\n')
            self.assertEqual(len(list(lint['discarded'](path))), 2)


if __name__ == '__main__':
    unittest.main()
