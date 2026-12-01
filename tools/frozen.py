#!/usr/bin/env python3
"""Freeze check: bench/ and judge/ must match the committed manifest FROZEN.sha256.

  frozen.py check              exit 1 and list the differences if any file was added, removed or changed
  frozen.py write              rewrite the manifest; refused unless bench/VERSION differs from the
                               committed one (a new benchmark version is being cut)
  frozen.py version-rule BASE  exit 1 if the manifest differs from the one at commit BASE while
                               bench/VERSION is the same (used by the GitHub Action)
"""
import hashlib, os, subprocess, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(REPO, 'FROZEN.sha256')


def current():
    out = {}
    for top in ('bench', 'judge'):
        for root, dirs, files in os.walk(os.path.join(REPO, top)):
            dirs[:] = sorted(d for d in dirs if d != '__pycache__')
            for fn in sorted(files):
                if fn.endswith('.pyc'):
                    continue
                path = os.path.join(root, fn)
                out[os.path.relpath(path, REPO).replace(os.sep, '/')] = hashlib.sha256(open(path, 'rb').read()).hexdigest()
    return out


def at(commit, path):
    """The content of a file at a commit, or None if git, the commit or the file is missing."""
    try:
        return subprocess.run(['git', '-C', REPO, 'show', '%s:%s' % (commit, path)], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=True).stdout.decode()
    except Exception:
        return None


def same_version_other_manifest(base, manifest_text):
    """True if commit `base` has a different manifest and the same bench/VERSION as the working tree."""
    old_manifest, old_version = at(base, 'FROZEN.sha256'), at(base, 'bench/VERSION')
    if old_manifest is None or old_version is None:
        return False
    version = open(os.path.join(REPO, 'bench', 'VERSION')).read()
    return old_manifest != manifest_text and old_version.strip() == version.strip()


def main():
    cur = current()
    text = ''.join('%s  %s\n' % (cur[k], k) for k in sorted(cur))
    if sys.argv[1:] == ['write']:
        if same_version_other_manifest('HEAD', text):
            print('refused: bench/ or judge/ changed and bench/VERSION is the committed one; a change needs a new version')
            return 1
        with open(MANIFEST, 'w') as f:
            f.write(text)
        print('wrote %d entries' % len(cur))
        return 0
    if sys.argv[1:2] == ['version-rule'] and len(sys.argv) == 3:
        base = sys.argv[2]
        if not base.strip('0') or at(base, 'FROZEN.sha256') is None:
            print('version rule: no earlier manifest to compare with (%s)' % (base or 'no commit given'))
            return 0
        if same_version_other_manifest(base, open(MANIFEST).read()):
            print('version rule: the manifest differs from the one at %s and bench/VERSION is the same' % base[:12])
            return 1
        print('version rule: holds against %s' % base[:12])
        return 0
    if sys.argv[1:] != ['check']:
        sys.stderr.write(__doc__)
        return 2
    old = {}
    for line in open(MANIFEST):
        h, k = line.rstrip('\n').split('  ', 1)
        old[k] = h
    bad = 0
    for k in sorted(set(old) | set(cur)):
        if k not in cur:
            print('removed  ', k); bad += 1
        elif k not in old:
            print('added    ', k); bad += 1
        elif old[k] != cur[k]:
            print('changed  ', k); bad += 1
    print('frozen check: %d files, %d differences' % (len(cur), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
