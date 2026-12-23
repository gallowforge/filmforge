#!/usr/bin/env python3
"""Docs check for filmforge. Runs in CI and locally, with no dependencies.

It fails when:
  - a relative link or image in any Markdown file does not resolve, or a #heading anchor does not exist
  - a README image is missing its dark or its light render, is not switched with <picture>, or its
    generator is incomplete
  - an image in docs/readme is not used anywhere (the social preview card is the one exception: it is
    uploaded in the repository settings and linked from no page), or the card is not 1280 x 640
  - a template is missing one of its required sections
  - a size budget is broken (per file, docs/readme, whole repository)
  - a text file contains a machine path, a private network address or right-to-left script
"""
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)

MAX_FILE = 2_000_000          # bytes, any single file
MAX_README_VISUALS = 3_000_000
MAX_REPO = 25_000_000
TEXT_EXT = {'.md', '.py', '.sh', '.yml', '.yaml', '.json', '.csv', '.txt', '.toml', '.svg', '.cfg', '.ini', ''}

TEMPLATES = {
    'templates/delivery-checklist.md': ['The deliverables matrix', 'Checks before calling it delivered', 'Archive'],
}

# every README image exists as NAME-dark.EXT and NAME-light.EXT and is switched by the reader's colour scheme
VARIANTS = ('-dark', '-light')
GENERATOR = ['build.py', 'session.py']
SESSION = Path('docs/readme/session.txt')    # the hero's text, as the tools printed it; the tests compare it
SOCIAL = Path('docs/readme/social.png')      # GitHub's social preview: 1280 x 640, set in Settings, linked from no page

errors = []


def err(msg):
    errors.append(msg)


def tracked_files():
    try:
        out = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                             capture_output=True, check=True).stdout.decode()
        files = [Path(f) for f in out.split('\0') if f]
        if files:
            return [f for f in files if f.exists()]
    except (OSError, subprocess.CalledProcessError):
        pass
    return [p.relative_to(ROOT) for p in ROOT.rglob('*') if p.is_file() and '.git' not in p.parts and 'node_modules' not in p.parts]


def slug(heading):
    s = re.sub(r'<[^>]+>', '', heading).strip().lower()
    s = ''.join(ch for ch in s if ch in ' -_' or unicodedata.category(ch)[0] in 'LN')
    return s.replace(' ', '-')


def strip_code(text):
    text = re.sub(r'^```.*?^```', '', text, flags=re.S | re.M)
    return re.sub(r'`[^`\n]*`', '', text)


def anchors_of(path, cache={}):
    if path not in cache:
        seen, out = {}, set()
        for line in strip_code(path.read_text(encoding='utf-8')).splitlines():
            m = re.match(r'^(#{1,6})\s+(.*?)\s*#*\s*$', line)
            if m:
                base = slug(m.group(2))
                n = seen.get(base, 0)
                out.add(base if n == 0 else f'{base}-{n}')
                seen[base] = n + 1
        cache[path] = out
    return cache[path]


files = tracked_files()
md_files = sorted(f for f in files if f.suffix == '.md')
used_images = set()
links_checked = anchors_checked = 0

# 1. Markdown links, images and anchors
LINK_RE = re.compile(r'!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)|(?:src|href|srcset)="([^"]+)"')
for md in md_files:
    text = strip_code(md.read_text(encoding='utf-8'))
    urls = []
    for m in LINK_RE.finditer(text):
        if m.group(1):
            urls.append(m.group(1))
        elif m.group(0).startswith('srcset'):
            urls += [part.split()[0] for part in m.group(2).split(',') if part.strip()]
        else:
            urls.append(m.group(2))
    for url in urls:
        if re.match(r'^[a-z]+:', url) or url.startswith('//'):
            continue
        links_checked += 1
        target, _, frag = url.partition('#')
        if frag in ('gh-dark-mode-only', 'gh-light-mode-only'):
            err(f'{md}: {url} switches by URL fragment; use <picture> with prefers-color-scheme')
            continue
        dest = (md.parent / target).resolve() if target else (ROOT / md).resolve()
        if not dest.exists():
            err(f'{md}: link to missing file {url}')
            continue
        if dest.is_file() and dest.suffix in {'.webp', '.png', '.jpg', '.svg'}:
            used_images.add(dest)
        if frag:
            anchors_checked += 1
            if dest.suffix != '.md':
                err(f'{md}: anchor on a non-Markdown target {url}')
            elif frag not in anchors_of(dest):
                err(f'{md}: missing anchor #{frag} in {dest.relative_to(ROOT)}')

# 2. README images: the generator, and a dark and a light render of each, switched with <picture>
src_dir = Path('docs/readme/src')
readme = Path('README.md').read_text(encoding='utf-8')
for name in GENERATOR:
    if not (src_dir / name).exists():
        err(f'{src_dir}/{name} is missing (the README images could not be rebuilt)')
if not SESSION.exists():
    err(f'{SESSION} is missing (run make shots)')
used_in_readme = set(re.findall(r'docs/readme/([\w-]+\.(?:webp|svg|png))', readme))
visuals = sorted({re.sub(r'-(dark|light)(\.\w+)$', r'\2', n) for n in used_in_readme})
for name in visuals:
    stem, ext = os.path.splitext(name)
    dark, light = (f'docs/readme/{stem}{v}{ext}' for v in VARIANTS)
    for out in (dark, light):
        if not Path(out).exists():
            err(f'{out} is missing (run make shots)')
    block = (rf'<picture>\s*<source media="\(prefers-color-scheme: dark\)" srcset="{re.escape(dark)}">\s*'
             rf'<img src="{re.escape(light)}" alt="[^"]{{40,}}" width="840">\s*</picture>')
    if not re.search(block, readme):
        err(f'README.md: {name} is not a <picture> with a dark source, a light <img>, alt text and width="840"')

# 3. No unused images, and the social card is the size GitHub asks for
for p in Path('docs/readme').glob('*'):
    if p.suffix in {'.webp', '.png', '.jpg', '.svg'} and p.resolve() not in used_images and p != SOCIAL:
        err(f'{p} is not used by any page')
if not SOCIAL.exists():
    err(f'{SOCIAL} is missing (run make shots)')
else:
    head = SOCIAL.read_bytes()[:24]
    size = (int.from_bytes(head[16:20], 'big'), int.from_bytes(head[20:24], 'big')) if head[:8] == b'\x89PNG\r\n\x1a\n' else None
    if size != (1280, 640):
        err(f'{SOCIAL} is {size}, not 1280 x 640')

# 4. Templates
for path, sections in TEMPLATES.items():
    p = Path(path)
    if not p.exists():
        err(f'{path} is missing')
        continue
    heads = {re.sub(r'^#+\s+', '', line).strip() for line in p.read_text(encoding='utf-8').splitlines() if line.startswith('#')}
    for s in sections:
        if s not in heads:
            err(f'{path}: missing section "{s}"')

# 5. Size budgets
total = readme_visuals = 0
for f in files:
    size = f.stat().st_size
    total += size
    if f.parts[:2] == ('docs', 'readme'):
        readme_visuals += size
    if size > MAX_FILE:
        err(f'{f} is {size / 1e6:.1f} MB (limit {MAX_FILE / 1e6:.0f} MB per file)')
if readme_visuals > MAX_README_VISUALS:
    err(f'docs/readme is {readme_visuals / 1e6:.1f} MB (limit {MAX_README_VISUALS / 1e6:.0f} MB)')
if total > MAX_REPO:
    err(f'the repository is {total / 1e6:.1f} MB (limit {MAX_REPO / 1e6:.0f} MB)')

# 6. Hygiene: machine paths, private addresses, right-to-left script
PATH_RE = re.compile(r'(?<![\w.])(?:/home/[a-z]|/Users/[A-Za-z]|[A-Z]:\\Users\\)')
IP_RE = re.compile(r'\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b')
RTL_RE = re.compile(r'[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]')
for f in files:
    if f.suffix not in TEXT_EXT or f == Path('scripts/check_docs.py'):
        continue
    for i, line in enumerate(f.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
        if PATH_RE.search(line):
            err(f'{f}:{i}: machine path')
        for ip in IP_RE.findall(line):
            if not ip.startswith('192.168.1.'):
                err(f'{f}:{i}: private address {ip}')
        if RTL_RE.search(line):
            err(f'{f}:{i}: right-to-left script')

print(f'{len(md_files)} Markdown files, {links_checked} relative links ({anchors_checked} anchors), '
      f'{len(visuals)} README images in dark and light, {len(TEMPLATES)} templates, '
      f'{total / 1e6:.1f} MB tracked ({readme_visuals / 1e3:.0f} KB in docs/readme)')
if errors:
    print(f'\n{len(errors)} problem(s):')
    for e in errors:
        print('  -', e)
    sys.exit(1)
print('docs check passed')
