"""Runs scripts/check_licences.py on a tiny made-up build. python3 -m unittest discover tests"""
import json, os, pathlib, subprocess, sys, tempfile, unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / 'scripts' / 'check_licences.py'
GPL = '/* under the terms of the GNU General Public License as published by */\n'
LGPL = '/* under the terms of the GNU Lesser General Public License as published by */\n'
DUAL = '/* GNU General Public License. Alternatively: Redistribution and use in source and binary */\n'


def archive(objects):
    """A static library the way Apple's tools write it: long names, objects padded to 8 bytes."""
    out = b'!<arch>\n'
    for name, data in objects:
        name = name.encode() + b'\0' * (4 - len(name) % 4)
        data = name + data + b'\n' * (-len(name + data) % 8)
        out += f'#1/{len(name):<13}{0:<12}{0:<6}{0:<6}{"100644":<8}{len(data):<10}'.encode() + b'`\n' + data
    return out


class CheckLicences(unittest.TestCase):
    def run_check(self, sources, linked, minimum=1, archives=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for d in ('vlc/modules', 'vlc/src', 'vlc/lib', 'vlc/compat', 'build/modules', 'contrib/foo'):
                (root / d).mkdir(parents=True)
            for path, text in sources.items():
                p = root / path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            (root / 'map.txt').write_text('# Object files:\n' + ''.join(f'[  1] {root}/{x}\n' for x in linked))
            for path, objects in (archives or {}).items():
                p = root / path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(archive(objects))
            out = subprocess.run(
                [sys.executable, str(SCRIPT), '--contrib', str(root / 'contrib'), '--vlc', str(root / 'vlc'),
                 '--vlc-build', str(root / 'build'), '--install', str(root / 'install'), '--minimum', str(minimum), str(root / 'map.txt')],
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

    def test_objects_in_the_merged_archive_are_traced_to_their_library(self):
        """Two packages have a decode.o; only the one from libopus is linked."""
        files = {'contrib/opus/libopus.a': '', 'contrib/opus/src/decode.c': LGPL, 'contrib/opus/src/decode.o': 'OPUS',
                 'contrib/flac/libflac.a': '', 'contrib/flac/tool/decode.c': GPL, 'contrib/flac/tool/decode.o': 'FLAC'}
        def check(objects):
            return self.run_check(files, ['x/libStaticLibVLC.a(StaticLibVLC.o)', 'x/libStaticLibVLC.a[7](decode.o)'], archives={
                'map.a': [('StaticLibVLC.o', b'own')] + objects,
                'install/libopus.a': [('decode.o', b'OPUS')], 'install/lib/libflac.a': [('decode.o', b'FLAC')]})
        code, out = check([('decode.o', b'OPUS')])
        self.assertEqual(code, 0, out)
        code, out = check([('decode.o', b'OPUS'), ('decode.o', b'FLAC')])
        self.assertEqual(code, 1)
        self.assertIn('GPL: flac/tool/decode.c  (in libflac.a(decode.o))', out)
        code, out = check([('decode.o', b'something else')])
        self.assertEqual(code, 1)
        self.assertIn('NO SOURCE FOUND: libStaticLibVLC.a(decode.o)', out)

    def test_the_mac_map_does_not_mention_the_module_list(self):
        files = {'contrib/lib/a/decode.c': '/* GNU General Public License */', 'contrib/lib/a/decode.o': 'gpl', 'contrib/lib/libx.a': ''}
        status, out = self.run_check(files, ['x/libStaticLibVLC.a(decode.o)'], archives={
            'map.a': [('StaticLibVLC.o', b'own'), ('decode.o', b'gpl')], 'install/libx.a': [('decode.o', b'gpl')]})
        self.assertEqual(status, 1)
        self.assertIn('GPL: ', out)

    def test_cmake_objects_belong_to_the_folder_they_were_built_for(self):
        """A test program has a bits.c of its own; the library's is another file."""
        files = {'contrib/flac/src/libFLAC/libFLAC.a': '',
                 'contrib/flac/src/libFLAC/bits.c': LGPL, 'contrib/flac/src/test_libFLAC/bits.c': GPL,
                 'contrib/flac/src/libFLAC/CMakeFiles/FLAC.dir/bits.c.o': 'LIB',
                 'contrib/flac/src/test_libFLAC/CMakeFiles/test_libFLAC.dir/bits.c.o': 'TEST'}
        def check(content):
            return self.run_check(files, ['x/libStaticLibVLC.a(StaticLibVLC.o)', 'x/libStaticLibVLC.a[7](bits.c.o)'], archives={
                'map.a': [('StaticLibVLC.o', b'own'), ('bits.c.o', content)], 'install/libFLAC.a': [('bits.c.o', content)]})
        code, out = check(b'LIB')
        self.assertEqual(code, 0, out)
        code, out = check(b'TEST')
        self.assertEqual(code, 1)
        self.assertIn('GPL: flac/src/test_libFLAC/bits.c', out)

    def test_every_exception_has_a_reason(self):
        for entry in json.loads(SCRIPT.with_name('licence-exceptions.json').read_text()):
            self.assertGreater(len(entry['reason']), 40)

    def test_unknown_object_and_empty_map_fail(self):
        code, out = self.run_check({'contrib/foo/libfoo.a': ''}, ['contrib/foo/libfoo.a(ghost.o)'])
        self.assertEqual(code, 1)
        self.assertIn('NO SOURCE FOUND', out)
        self.assertEqual(self.run_check({}, [], minimum=1)[0], 1)


if __name__ == '__main__':
    unittest.main()
