"""python3 -m unittest discover tests"""
import pathlib, sys, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'scripts'))
from privacy_manifest import manifest


class PrivacyManifest(unittest.TestCase):
    def uses(self, symbols):
        return [e['NSPrivacyAccessedAPIType'].replace('NSPrivacyAccessedAPICategory', '') for e in manifest(symbols)['NSPrivacyAccessedAPITypes']]

    def test_names_what_the_binary_calls(self):
        self.assertEqual(self.uses('                 U _fstat\n                 U _mach_absolute_time\n                 U _malloc\n'),
                         ['FileTimestamp', 'SystemBootTime'])
        self.assertEqual(self.uses('_OBJC_CLASS_$_NSUserDefaults\n_statvfs\n'), ['UserDefaults', 'DiskSpace'])

    def test_similar_names_do_not_count(self):
        self.assertEqual(self.uses('U _status\nU _vlc_stat\nU _statistics\nU _xstat\n'), [])


if __name__ == '__main__':
    unittest.main()
