"""Runs scripts/check_licences.py on a tiny made-up build. python3 -m unittest discover tests"""
import os, pathlib, subprocess, sys, tempfile, unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / 'scripts' / 'check_licences.py'
GPL = '/* under the terms of the GNU General Public License as published by */\n'
LGPL = '/* under the terms of the GNU Lesser General Public License as published by */\n'
DUAL = '/* GNU General Public License. Alternatively: Redistribution and use in source and binary */\n'


class CheckLicences(unittest.TestCase):
    def run_check(self, sources, linked, minimum=1):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for d in ('vlc/modules', 'vlc/src', 'vlc/lib', 'vlc/compat', 'build/modules', 'contrib/foo'):
                (root / d).mkdir(parents=True)
            for path, text in sources.items():
                p = root / path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            (root / 'map.txt').write_text('# Object files:\n' + ''.join(f'[  1] {root}/{x}\n' for x in linked))
            out = subprocess.run(
                [sys.executable, str(SCRIPT), '--contrib', str(root / 'contrib'), '--vlc', str(root / 'vlc'),
                 '--vlc-build', str(root / 'build'), '--minimum', str(minimum), str(root / 'map.txt')],
                capture_output=True, text=True)
            return out.returncode, out.stdout + out.stderr

    def test_clean_build_passes(self):
        code, out = self.run_check(
            {'contrib/foo/libfoo.a': '', 'contrib/foo/a.c': LGPL, 'contrib/foo/b.c': DUAL},
            ['contrib/foo/libfoo.a(a.o)', 'contrib/foo/libfoo.a[4](b.o)'])
        self.assertEqual(code, 0, out)

    def test_gpl_source_fails_only_when_linked(self):
        files = {'contrib/foo/libfoo.a': '', 'contrib/foo/a.c': LGPL, 'contrib/foo/tool.c': GPL}
        self.assertEqual(self.run_check(files, ['contrib/foo/libfoo.a(a.o)'])[0], 0)
        code, out = self.run_check(files, ['contrib/foo/libfoo.a(a.o)', 'contrib/foo/libfoo.a(tool.o)'])
        self.assertEqual(code, 1)
        self.assertIn('GPL: foo/tool.c', out)

    def test_gpl_header_reached_through_another_header_fails(self):
        code, out = self.run_check(
            {'contrib/foo/libfoo.a': '', 'contrib/foo/a.c': LGPL + '#include "one.h"\n',
             'contrib/foo/one.h': LGPL + '#include "two.h"\n', 'contrib/foo/two.h': GPL},
            ['contrib/foo/libfoo.a(a.o)'])
        self.assertEqual(code, 1)
        self.assertIn('GPL: foo/two.h', out)

    def test_plugin_is_matched_to_the_file_its_makefile_lists(self):
        files = {'vlc/modules/access/Makefile.am': 'libfile_plugin_la_SOURCES = access/file.c\n',
                 'vlc/modules/access/file.c': LGPL, 'vlc/modules/logger/file.c': GPL,
                 'build/modules/.libs/libfile_plugin.a': ''}
        self.assertEqual(self.run_check(files, ['x/libfile_plugin.a(file.o)'])[0], 0)

    def test_unknown_object_and_empty_map_fail(self):
        code, out = self.run_check({'contrib/foo/libfoo.a': ''}, ['contrib/foo/libfoo.a(ghost.o)'])
        self.assertEqual(code, 1)
        self.assertIn('NO SOURCE FOUND', out)
        self.assertEqual(self.run_check({}, [], minimum=1)[0], 1)


if __name__ == '__main__':
    unittest.main()
