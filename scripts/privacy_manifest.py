#!/usr/bin/env python3
"""Writes the PrivacyInfo.xcprivacy that App Store Connect asks for in every framework.

  nm -u <binary> | privacy_manifest.py <framework folder>

VLCKit collects nothing. Apple also wants a reason for some system calls, so this looks which of them the finished binary
really uses. The names and the reason codes are from Apple's page "Describing use of required reason API".
"""
import plistlib, re, sys

USES = {
    # Preferences of the app itself.
    'UserDefaults': (r'_OBJC_CLASS_\$_NSUserDefaults', 'CA92.1'),
    # Sizes and dates of files inside the app's own folders.
    'FileTimestamp': (r'_(?:f|l)?stat(?:\$INODE64|64)?|_fstatat(?:\$INODE64)?|_f?getattrlist(?:at|bulk)?', 'C617.1'),
    # Clocks that measure how long something takes.
    'SystemBootTime': (r'_mach_absolute_time|_mach_continuous_time', '35F9.1'),
    # Free space before writing.
    'DiskSpace': (r'_f?statv?fs(?:\$INODE64|64)?', 'E174.1'),
}


def manifest(symbols):
    names = {line.split()[-1] for line in symbols.splitlines() if line.strip()}
    entries = []
    for category, (pattern, reason) in USES.items():
        if any(re.fullmatch(pattern, name) for name in names):
            entries.append({'NSPrivacyAccessedAPIType': f'NSPrivacyAccessedAPICategory{category}',
                            'NSPrivacyAccessedAPITypeReasons': [reason]})
    return {'NSPrivacyTracking': False, 'NSPrivacyTrackingDomains': [], 'NSPrivacyCollectedDataTypes': [],
            'NSPrivacyAccessedAPITypes': entries}


if __name__ == '__main__':
    found = manifest(sys.stdin.read())
    # Every VLC build measures time and reads files: nothing found means the symbols weren't readable.
    if len(found['NSPrivacyAccessedAPITypes']) < 2:
        sys.exit('error: no system calls found in the binary')
    with open(sys.argv[1] + '/PrivacyInfo.xcprivacy', 'wb') as f:
        plistlib.dump(found, f)
    print('Privacy manifest: ' + ', '.join(e['NSPrivacyAccessedAPIType'][28:] for e in found['NSPrivacyAccessedAPITypes']))
