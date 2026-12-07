#!/usr/bin/env python3
"""Build step for the nexttick.it landing and the page for teams:
- templates/landing.html (hand-written, Russian source text) becomes docs/ru.html, docs/uk.html, docs/en.html and
  docs/index.html;
- templates/business.html becomes docs/business/ru.html, uk.html and en.html (/business and /business/ are the
  language-sniffing stubs of templates/sniff.stubs.json). It shares the landing's first script and styles, copied
  in from templates/landing.html, and its scripts (docs/landing/), adding its own text in docs/business/.
It writes each page's V hash table (sha1[:10] of every script the page loads, used as ?v= cache busters), renders
the analytics blocks the other nexttick.it pages carry (tools/lib/landing-analytics.mjs) and prerenders uk/en with
the same translation rule the page applies at runtime (tools/lib/landing-i18n-prerender.mjs).
Run after editing templates/landing.html, templates/business.html, anything in docs/landing/ or docs/business/ or
templates/_partials/analytics: `npm run build:landing`. `--check` writes nothing and fails when any output is not
what a build would make (part of npm test)."""
import hashlib, json, re, subprocess, sys, os, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(ROOT, 'templates')
DOCS = os.path.join(ROOT, 'docs')
PRE = os.path.join(ROOT, 'tools', 'lib', 'landing-i18n-prerender.mjs')
ANALYTICS = os.path.join(ROOT, 'tools', 'lib', 'landing-analytics.mjs')
CHECK = '--check' in sys.argv[1:]

read = lambda f: open(f, encoding='utf-8').read()
digest = lambda f: hashlib.sha1(open(f'{DOCS}/{f}', 'rb').read()).hexdigest()[:10]

def set_v(s, scripts):
    """the page's `const V = {…};`: its scripts, keyed as the page names them, with their hashes"""
    V = {key: digest(path) for key, path in scripts.items()}
    s, n = re.subn(r'  const V = \{.*?\};\n', lambda m: f'  const V = {json.dumps(V)};\n', s)
    assert n == 1
    return s, V

def fill(s, tag, body):
    s, n = re.subn(rf'(<!-- {tag}:[^\n]*-->\n).*?(<!-- /{tag} -->)', lambda m: m.group(1) + body + '\n' + m.group(2), s, flags=re.S)
    assert n == 1, tag
    return s

# the analytics tags, consent loader and bot-link attribution: the ones every nexttick.it page renders
blocks = json.loads(subprocess.run(['node', ANALYTICS], capture_output=True, text=True, encoding='utf-8', check=True).stdout)
def analytics(s):
    return fill(fill(s, 'analytics', blocks['head']), 'attribution', blocks['body'])

# what differs per language beyond the text: the page's own address (canonical, link preview), the preview's
# locale and picture, the legal pages in that language, links to the other page in that language, and the Latin
# "Cookie" link, which the English pages and the consent banner call "Cookies"
def localise(page, lang, base, links):
    subs = [(f'<link rel="canonical" href="https://nexttick.it{base}ru.html">', f'<link rel="canonical" href="https://nexttick.it{base}{lang}.html">'),
            (f'<meta property="og:url" content="https://nexttick.it{base}ru.html">', f'<meta property="og:url" content="https://nexttick.it{base}{lang}.html">'),
            ('<meta property="og:locale" content="ru_RU">', f'<meta property="og:locale" content="{ {"uk": "uk_UA", "en": "en_US"}[lang] }">'),
            (f'content="https://nexttick.it{base}{"landing/" if base == "/" else ""}og-ru.jpg"', f'content="https://nexttick.it{base}{"landing/" if base == "/" else ""}og-{lang}.jpg"')]
    subs += [(f'href="/{doc}/ru.html"', f'href="/{doc}/{lang}.html"') for doc in ('offer', 'privacy', 'consent')]
    if lang == 'en': subs.append(('data-nt-consent-open>Cookie</a>', 'data-nt-consent-open>Cookies</a>'))
    for a, b in subs:
        assert page.count(a) == 1, (lang, a)
        page = page.replace(a, b)
    for other in links:  # every link to the other page, wherever it is
        a, b = f'href="{other}ru.html"', f'href="{other}{lang}.html"'
        assert page.count(a) >= 1, (lang, a)
        page = page.replace(a, b)
    return page

def prerender(s, dicts, lang):
    """uk/en from the ru source: the elements' Russian text through the merged dictionaries"""
    with tempfile.TemporaryDirectory() as tmp:
        src, dic, out = (os.path.join(tmp, f) for f in ('page.html', 'i18n.js', 'out.html'))
        open(src, 'w', encoding='utf-8').write(s)
        open(dic, 'w', encoding='utf-8').write('\n'.join(read(f'{DOCS}/{d.format(lang=lang)}') for d in dicts))
        r = subprocess.run(['node', PRE, src, dic, out], capture_output=True, text=True, encoding='utf-8', check=True)
        missing = json.loads(r.stdout)
        assert not missing, (lang, missing)
        page = read(out)
    assert page.count('<html lang="ru">') == 1
    return page.replace('<html lang="ru">', f'<html lang="{lang}" data-lang="{lang}">')

outputs, hashes = {}, {}

# ── the landing ──────────────────────────────────────────────────────────────────────────────────────────────
LANDING_SRC = read(os.path.join(TEMPLATES, 'landing.html'))
s, hashes['landing'] = set_v(LANDING_SRC, {f: f'landing/{f}' for f in ['i18n.uk.js', 'i18n.en.js', 'guild-api.js', 'app.js']})
s = analytics(s)

# The bare domain serves index.html when Cloudflare's locale rewrite of "/" does not apply: it is the ru page,
# and its first script sends a visitor with a saved or browser language other than ru to that page before
# anything else loads. The canonical stays /ru.html, so the two are not rival URLs in search.
ROOT_REDIRECT = '''<script>
  (function () {
    var LOCS = ["uk", "ru", "en"], here = "ru", loc;
    try { loc = localStorage.getItem("lang"); } catch (e) {}
    if (LOCS.indexOf(loc) < 0) {
      loc = here;
      var langs = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || ""];
      for (var i = 0; i < langs.length; i++) {
        var t = (langs[i] || "").toLowerCase();
        if (t.indexOf("uk") === 0) { loc = "uk"; break; }
        if (t.indexOf("ru") === 0) { loc = "ru"; break; }
        if (t.indexOf("en") === 0) { loc = "en"; break; }
      }
    }
    if (loc !== here) location.replace("/" + loc + ".html" + location.search + location.hash);
  })();
</script>
'''
VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
assert s.count(VIEWPORT) == 1
outputs[f'{DOCS}/ru.html'] = s
outputs[f'{DOCS}/index.html'] = s.replace(VIEWPORT, VIEWPORT + ROOT_REDIRECT)
for lang in ('uk', 'en'):
    outputs[f'{DOCS}/{lang}.html'] = localise(prerender(s, ['landing/i18n.{lang}.js'], lang), lang, '/', ['/business/'])

# ── /business: the landing's first script and styles, its own text ──────────────────────────────────────────
head = re.search(r'<script>\n  // uk/en are built with data-lang.*?</script>\n', LANDING_SRC, re.S)
styles = re.search(r'<style>\n/\* Shared tokens.*</style>\n(?=<!-- analytics:)', LANDING_SRC, re.S)
assert head and styles and re.fullmatch(r'(?:<style>\n.*?</style>\n)+', styles.group(0), re.S), 'the landing head changed: check what /business copies'
s = fill(read(os.path.join(TEMPLATES, 'business.html')), 'landing-head', head.group(0) + styles.group(0).rstrip('\n'))
s, hashes['business'] = set_v(s, {f: f for f in ['landing/i18n.uk.js', 'landing/i18n.en.js', 'business/i18n.uk.js', 'business/i18n.en.js', 'landing/guild-api.js', 'landing/app.js']})
s = analytics(s)
outputs[f'{DOCS}/business/ru.html'] = s
for lang in ('uk', 'en'):
    page = prerender(s, ['landing/i18n.{lang}.js', 'business/i18n.{lang}.js'], lang)
    outputs[f'{DOCS}/business/{lang}.html'] = localise(page, lang, '/business/', ['/'])

if CHECK:
    stale = [os.path.relpath(f, ROOT) for f, text in outputs.items() if not os.path.exists(f) or read(f) != text]
    if stale:
        print('the landing pages are out of date — run `npm run build:landing`: ' + ', '.join(stale))
        sys.exit(1)
    print('LANDING BUILD UP TO DATE')
else:
    for f, text in outputs.items(): open(f, 'w', encoding='utf-8').write(text)
    print(json.dumps(hashes))
