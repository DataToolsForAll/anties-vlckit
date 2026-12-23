#!/usr/bin/env python3
"""Fails when GPL code ended up in a build.

  check_licences.py --contrib <dir>... --vlc-build <dir>... --vlc <dir> [--install <dir>...] [--kit <dir>] <linker map>...

The linker map lists every object file inside the finished framework. For each one this finds the
source file it was compiled from, plus every header that source includes from the same package, and
reads the license at the top. A file counts as GPL when it names the GNU GPL and offers no LGPL or
permissive alternative. An object whose source can't be found is also a failure, so nothing is
skipped silently. Known exceptions are in licence-exceptions.json, each with its reason.

VLCKit first merges all libraries into one archive, so its map names only that. When the merged
archive lies next to the map (same name, .a instead of .txt), each object in it is traced back to the
installed library with the very same object, by content.
"""
import argparse, collections, functools, hashlib, json, os, re, sys

SOURCE = ('.c', '.cc', '.cpp', '.cxx', '.m', '.mm', '.S', '.s', '.asm')
OBJECT = re.compile(r'(\S[^\n]*?/)?([^/\s()]+\.a)(?:\[\d+\])?\(([^()\n]+\.o)\)')
INCLUDE = re.compile(r'^\s*[#%]\s*(?:include|import)\s*["<]([^">]+)[">]', re.M)


def licence(text):
    """'gpl', 'choice' (GPL or something else) or '' for a file's opening comment."""
    head = re.sub(r'[\s*#/;]+', ' ', text[:9000])
    rest = re.sub(r'(Lesser|Library) General Public License', '', head)
    if not re.search(r'GNU General Public Licen|under the GPL|\bGPL', rest):
        return ''
    other = (r'(Lesser|Library) General Public|LGPL|Redistribution and use|Permission is hereby granted'
             r'|Apache-2\.0|special exception')
    return 'choice' if re.search(other, head) else 'gpl'


def read(path):
    with open(path, encoding='utf-8', errors='replace') as f:
        return f.read()


def digest(data):
    return hashlib.sha256(data.rstrip(b'\0\n')).hexdigest()       # archives pad objects differently


def members(path):
    """(object name, digest) for every object in a static library."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:8] != b'!<arch>\n':
        sys.exit(f'error: {path} is not a static library for one processor type')
    at = 8
    while at + 60 <= len(data):
        head = data[at:at + 60]
        name, size = head[:16].decode().strip(), int(head[48:58])
        body = data[at + 60:at + 60 + size]
        at += 60 + size + size % 2
        if name.startswith('#1/'):
            n = int(name[3:])
            name, body = body[:n].rstrip(b'\0').decode(), body[n:]
        name = name.rstrip('/')
        if name.endswith('.o'):
            yield name, digest(body)


class Tree:
    """All files of one package, or of VLC itself."""

    def __init__(self, root):
        self.root = root
        self.by_name = collections.defaultdict(list)
        self.objects = collections.defaultdict(list)
        self.archives = set()
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ('.git', 'autom4te.cache')]
            for name in files:
                if name.endswith('.o'):
                    self.objects[name].append(os.path.join(folder, name))
                elif name.endswith('.a'):
                    self.archives.add(name)
                else:
                    self.by_name[name].append(os.path.join(folder, name))

    @functools.cached_property
    def by_digest(self):
        out = collections.defaultdict(list)
        for paths in self.objects.values():
            for p in paths:
                with open(p, 'rb') as f:
                    out[digest(f.read())].append(p)
        return out

    def built(self, obj, content):
        """Where object `obj` was built: the very same file if it is there, else every file of that name."""
        return (self.by_digest.get(content) if content else None) or self.objects.get(obj, [])

    def sources(self, obj, object_dirs):
        """Candidate sources for object file `obj`, best match first."""
        base = obj[:-2]
        base = re.sub(r'^lt\d+-', '', base)                       # libtool: second file of that name
        base = re.sub(r'^.*_l?a-', '', base)                      # automake: libfoo_la-bar.o
        names = [base] if base.endswith(SOURCE) else [base + ext for ext in SOURCE]
        found = [p for n in names for p in self.by_name.get(n, [])]
        if not found:                                              # meson: src_dir_file.c.o
            found = [p for n, paths in self.by_name.items() if n.endswith(SOURCE) and base.endswith(n)
                     for p in paths
                     if os.path.relpath(p, self.root).replace(os.sep, '_').endswith(base)]
        if len(found) > 1:                                         # same folder as the object file
            def shared(p):
                tail = os.path.dirname(p).split(os.sep)
                best = 0
                for d in object_dirs:
                    # cmake builds src/x.c as src/CMakeFiles/target.dir/x.c.o
                    d = re.sub(r'[/\\]CMakeFiles[/\\][^/\\]+\.dir(?=[/\\]|$)', '', d)
                    parts = [x for x in d.split(os.sep) if x != '.libs']
                    n = 0
                    while n < min(len(tail), len(parts)) and tail[-1 - n] == parts[-1 - n]:
                        n += 1
                    best = max(best, n)
                return best
            top = max(map(shared, found))
            if top:
                found = [p for p in found if shared(p) == top]
        return found

    @functools.lru_cache(maxsize=None)
    def includes(self, path):
        """Files of this package that `path` includes directly."""
        out = []
        for want in INCLUDE.findall(read(path)):
            near = os.path.normpath(os.path.join(os.path.dirname(path), want))
            if os.path.isfile(near):
                out.append(near)
                continue
            tail = os.sep + os.path.normpath(want).replace('/', os.sep).lstrip('.' + os.sep)
            out += [p for p in self.by_name.get(os.path.basename(want), []) if p.endswith(tail)]
        return out

    def closure(self, start):
        """`start` and everything it includes, each with the file that pulled it in."""
        seen, todo = {start: None}, [start]
        while todo:
            path = todo.pop()
            for inc in self.includes(path):
                if inc not in seen:
                    seen[inc] = path
                    todo.append(inc)
        return seen


def plugin_sources(modules):
    """Plugin archive name -> the source paths its Makefile.am lists."""
    out = collections.defaultdict(set)
    for folder, _, files in os.walk(modules):
        if 'Makefile.am' not in files:
            continue
        text = read(os.path.join(folder, 'Makefile.am')).replace('\\\n', ' ')
        values = collections.defaultdict(str)
        for name, value in re.findall(r'^(\w+)\s*\+?=(.*)$', text, re.M):
            values[name] += ' ' + value
        for name, value in values.items():
            if name.endswith('_la_SOURCES'):
                value = re.sub(r'\$\((\w+)\)', lambda m: values.get(m[1], ''), value)
                out[name[:-len('_la_SOURCES')] + '.a'].update(value.split())
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--contrib', action='append', default=[], help='VLC contrib build folder')
    ap.add_argument('--vlc', required=True, help='VLC source folder')
    ap.add_argument('--vlc-build', action='append', default=[], help='VLC build folder')
    ap.add_argument('--install', action='append', default=[], help='folder with the installed static libraries')
    ap.add_argument('--kit', help='VLCKit source folder')
    ap.add_argument('--minimum', type=int, default=1000, help='fail when fewer objects are listed')
    ap.add_argument('maps', nargs='+')
    a = ap.parse_args()

    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'licence-exceptions.json')) as f:
        exceptions = json.load(f)

    installed = collections.defaultdict(set)                       # digest -> {(library, object)}
    for root in a.install:
        for folder, _, files in os.walk(root, followlinks=True):
            for name in files:
                if name.endswith('.a'):
                    for obj, content in members(os.path.join(folder, name)):
                        installed[content].add((name, obj))

    linked, direct, untraced = set(), set(), []
    for m in a.maps:
        text = read(m)
        found = {(g[1], g[2]) for g in OBJECT.findall(text)}
        merged = os.path.splitext(m)[0] + '.a'
        if os.path.isfile(merged):
            # The merged archive is the only one that also holds VLCKit's own StaticLibVLC.o.
            name = next((x for x, obj in found if obj == 'StaticLibVLC.o'), None)
            # On the Mac nothing needs that object, so it isn't linked; there the library's own name tells.
            name = name or next((x for x, _ in found if x == 'libStaticLibVLC.a'), None)
            if not name:
                sys.exit(f'error: {m} does not mention the merged archive')
            contents = collections.defaultdict(set)
            for obj, content in members(merged):
                contents[obj].add(content)
            for obj in {o for x, o in found if x == name}:
                if obj == 'StaticLibVLC.o':
                    direct.add(obj)
                for content in contents.get(obj, {None}) if obj != 'StaticLibVLC.o' else ():
                    origin = sorted(installed.get(content, ()))
                    if origin:
                        linked.add((*origin[0], content))
                    else:
                        untraced.append(f'{name}({obj}) is in none of the installed libraries')
            found = {f for f in found if f[0] != name}
        linked |= {(x, obj, None) for x, obj in found}
        # objects linked without an archive: VLCKit's own Objective-C files
        direct |= {os.path.basename(x) for x in re.findall(r'^\[\s*\d+\]\s+(/\S[^\n()]*\.o)$', text, re.M)}

    packages = [Tree(os.path.join(c, d)) for c in a.contrib for d in sorted(os.listdir(c))
                if os.path.isdir(os.path.join(c, d))]
    vlc = {d: Tree(os.path.join(a.vlc, d)) for d in ('modules', 'src', 'lib', 'compat')}
    core = {'libvlccore.a': ['src', 'compat'], 'libvlc.a': ['lib'], 'libcompat.a': ['compat']}
    listed = plugin_sources(os.path.join(a.vlc, 'modules'))
    builds = [Tree(b) for b in a.vlc_build]
    kit = [Tree(os.path.join(a.kit, d)) for d in ('Sources', 'Headers')] if a.kit else []

    gpl, missing, checked = {}, untraced, 0

    def check(trees, archive, obj, dirs, only=()):
        nonlocal checked
        ok = False
        for t in trees:
            found = t.sources(obj, [] if only else dirs)
            named = [s for s in found if os.path.relpath(s, t.root).replace(os.sep, '/') in only]
            for src in named or found:
                ok = True
                checked += 1
                chain = t.closure(src)
                for path in chain:
                    if licence(read(path)) == 'gpl':
                        rel = os.path.relpath(path, os.path.dirname(t.root)).replace(os.sep, '/')
                        if not any(re.search(e['file'], rel) for e in exceptions):
                            gpl.setdefault(rel, f'{archive}({obj})')
        return ok

    for archive, obj, content in sorted(linked, key=str):
        owners = [t for t in packages if archive in t.archives]
        dirs = [os.path.dirname(p) for t in owners + builds for p in t.built(obj, content)]
        if any(archive in b.archives for b in builds):
            trees = [vlc[d] for d in core.get(archive, ['modules'])]
            # libhttps_plugin.a(libvlc_http_la-file.o): the prefix names the library that lists file.c
            part = re.match(r'(?:lt\d+-)?(\w+)_la-', obj)
            only = listed.get(part[1] + '.a') if part else None
            ok = (check(trees, archive, obj, dirs, only or listed.get(archive, ()))
                  or check(builds, archive, obj, dirs))        # generated while building
        else:
            ok = check(owners or packages, archive, obj, dirs)
        if not ok and not any(re.search(e['file'], f'{archive}({obj})') for e in exceptions):
            missing.append(f'{archive}({obj})')
    for obj in sorted(direct):
        if kit and not check(kit, 'VLCKit', obj, []) and not re.search(r'_vers\.o$', obj):
            missing.append(obj)

    print(f'{len(linked)} library objects and {len(direct)} VLCKit objects, {checked} source files checked')
    for rel, user in sorted(gpl.items()):
        print(f'GPL: {rel}  (in {user})')
    for m in missing:
        print(f'NO SOURCE FOUND: {m}')
    if len(linked) < a.minimum:
        print(f'error: only {len(linked)} objects listed, expected at least {a.minimum}')
        return 1
    if gpl or missing:
        return 1
    print('No GPL code found.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
