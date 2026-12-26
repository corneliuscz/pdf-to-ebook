"""Verify a built book and make the MOBI.   check.py WORKDIR [--no-mobi] [--shots c02,c05]
epubcheck, Kindle conversion (only if Calibre is there), MOBI<->EPUB comparison, screenshots (WORKDIR/shots.png):
top row = styled, bottom row = a reader that ignores the book's CSS, stretches pictures, dark theme.
With transcribed formulas also WORKDIR/math/compare-NN.png: print on the left, MathML on the right."""
import sys, os, re, io, glob, json, html, shutil, subprocess as sp, collections, contextlib, concurrent.futures as cf
sys.stdout.reconfigure(encoding='utf8'); wd = os.path.abspath(sys.argv[1]).replace('\\', '/'); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import tools; c = json.load(open(f'{wd}/book.json', encoding='utf8'))
def need(n):
    p = getattr(tools, n)()
    if not p: raise RuntimeError(f'{n} is missing - run setup.sh')
    return p
def epubcheck(f='book.epub'):
    r = sp.run([need('java'), '-jar', need('epubcheck'), f'{wd}/{f}'], capture_output=True, text=True, encoding='utf8', errors='replace', timeout=110); t = r.stdout + r.stderr
    if 'Messages:' not in t: raise RuntimeError('epubcheck gave no result: ' + t[-400:])
    return f'epubcheck {f}: ' + ' | '.join(x[:200] for x in t.split('\n') if re.match('Messages|ERROR|FATAL|WARN', x))[:1500]
def tx(h): h = re.sub(r'(?s)<head>.*?</head>|<style.*?</style>|<title>.*?</title>|<\?xml.*?\?>', '', h); return re.sub(r'\s', '', html.unescape(re.sub('<[^>]+>', '', h)))
def formulas_():
    """print and transcript side by side, in the browser that makes the screenshots"""
    import pymupdf, base64; from formulas import mathml
    ch = tools.browser(); L = [i for i in json.load(open(f'{wd}/math.json', encoding='utf8')) if i.get('tex') and i['kind'] == 'display' and not i.get('skip')]
    if '--formulas' in sys.argv: w = sys.argv[sys.argv.index('--formulas') + 1].split(','); L = [i for i in L if i['id'] in w]
    if not ch: return 'no browser to compare the formulas'
    d = pymupdf.open(c['pdf']); os.makedirs(f'{wd}/math', exist_ok=True); o = []; root = ['--no-sandbox'] if hasattr(os, 'geteuid') and os.geteuid() == 0 else []
    for f in glob.glob(f'{wd}/math/compare-*'): os.remove(f)
    def one(k):
        G = L[k:k + 12]; h = '<meta charset="utf-8"><style>body{margin:0;font:15px sans-serif;width:1500px}div{display:flex;align-items:center;border-bottom:1px solid #ccc;height:148px;overflow:hidden}b{width:110px;color:#c00;font-weight:400;font-size:12px}i{width:680px}img{max-width:670px;max-height:140px}u{text-decoration:none;width:700px;font-size:21px}</style>'
        for i in G:
            r = pymupdf.Rect(i['clip']); z = min(2, 670 / r.width); q = d[i['page']].get_pixmap(matrix=pymupdf.Matrix(z, z), clip=r).tobytes('png'); m, bad = mathml(i['tex'], True); h += f'<div><b>{i["id"]}</b><i><img src="data:image/png;base64,{base64.b64encode(q).decode()}"></i><u>{m or html.escape(str(bad))}</u></div>'
        n = f'{wd}/math/compare-{k // 12 + 1:02d}'; open(n + '.html', 'w', encoding='utf8').write(h)
        with contextlib.suppress(sp.TimeoutExpired): sp.run([ch, *root, '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={wd}/math/prof{k}', f'--window-size=1500,{149 * len(G)}', f'--screenshot={n}.png', 'file:///' + n.lstrip('/') + '.html'], capture_output=True, timeout=30)
        shutil.rmtree(f'{wd}/math/prof{k}', ignore_errors=True); os.remove(n + '.html'); return n + '.png' if os.path.exists(n + '.png') else n + '.png MISSING'
    for k in range(0, len(L), 12): o.append(one(k))      # one after another: a page of a PDF cannot be read from two threads
    return f'formulas to compare: {len(L)} in ' + ', '.join(o)
def mobi_():
    from PIL import Image; import mobi
    env = {**os.environ, 'CALIBRE_CONFIG_DIRECTORY': f'{wd}/calcfg', 'CALIBRE_TEMP_DIR': wd}; m = f'{wd}/book.mobi'
    if os.path.exists(m): os.remove(m)
    src = 'mobi-source.epub' if os.path.exists(f'{wd}/mobi-source.epub') else 'book.epub'; ou = 'out-mobi' if src[0] == 'm' else 'out'      # a book with formulas has its own pictures for Kindle
    nil = '//*[false()]'; r = sp.run([need('calibre'), f'{wd}/{src}', m, '--output-profile', 'kindle', '--mobi-file-type', 'both', '--mobi-keep-original-images', '--no-inline-toc', '--chapter', nil,
        '--page-breaks-before', nil, '--chapter-mark', 'none', '--disable-font-rescaling', '--title', c['title'], '--authors', ' & '.join(a for a in c['authors'] if a.strip()) or 'Unknown', '--language', c['language'][:2]], env=env, capture_output=True, text=True, encoding='utf8', errors='replace', timeout=110)
    log = r.stdout + r.stderr; open(f'{wd}/convert.log', 'w', encoding='utf8').write(log)
    if not os.path.exists(m): return 'MOBI FAILED: ' + log[-600:]
    o = [f"mobi: {os.path.getsize(m)} B, bad images {len(re.findall('Bad image', log))}"]
    with contextlib.redirect_stdout(io.StringIO()): t, _ = mobi.extract(m)
    try:
        rd = lambda p: ''.join(open(x, encoding='utf8', errors='replace').read() for x in sorted(glob.glob(p))); E = rd(f'{wd}/{ou}/OEBPS/text/*.xhtml'); K = rd(f'{t}/mobi8/OEBPS/Text/part*.xhtml'); M = rd(f'{t}/mobi7/book.html')
        for n, h in (('KF8', K), ('MOBI6', M)):
            a, b = collections.Counter(tx(E).lower()), collections.Counter(tx(h).lower()); o.append(f"{n}: chars missing {sum((a - b).values())} extra {sum((b - a).values())} | img {h.count('<img')} of {E.count('<img')} (cover may be 1 less) | unresolved {h.count('kindle:embed') + h.count('recindex=')} | links {len(re.findall('<a [^>]*href', h))} of {len(re.findall('<a [^>]*href', E))}")
        bad = 0
        for f in glob.glob(f'{t}/mobi8/OEBPS/Images/*') + glob.glob(f'{t}/mobi7/Images/*'):
            try: Image.open(f).load()
            except Exception: bad += 1
        o.append(f'unreadable pictures in MOBI: {bad}' + (f', formulas turned into GIF {len(glob.glob(t + "/mobi8/OEBPS/Images/*.gif"))}' if ou != 'out' else ''))
    finally: shutil.rmtree(t, ignore_errors=True)      # temp dir made by mobi.extract
    return '\n'.join(o)
def shots():
    from PIL import Image
    ch = tools.browser(); root = ['--no-sandbox'] if hasattr(os, 'geteuid') and os.geteuid() == 0 else []      # Chrome refuses to start as root with its sandbox on
    if not ch: return 'no browser for screenshots'
    if '--shots' in sys.argv: F = sys.argv[sys.argv.index('--shots') + 1].split(',')
    else: L = sorted(glob.glob(f'{wd}/out/OEBPS/text/c[0-9]*.xhtml'), key=lambda p: -open(p, encoding='utf8').read().count('<figure')); F = ['contents'] + [os.path.basename(p)[:-6] for p in L[:2]] + [os.path.basename(sorted(L)[-1])[:-6]]
    st = '<style>body{background:#1e1e1e;color:#e6e6e0;font:20px Georgia;margin:30px 50px;line-height:1.6}img{width:100%;height:auto}figure{margin:0}</style>'; J = []; os.makedirs(f'{wd}/sim', exist_ok=True)
    for i, q in enumerate(F):
        f, _, frag = q.partition('#'); h = open(f'{wd}/out/OEBPS/text/{f}.xhtml', encoding='utf8').read()
        if frag:                       # start the picture at an element, e.g. c03#p37-1
            k = h.index(f'id="{frag}"'); k = h.rindex('<', 0, k); b = h.index('<body>') + 6; h = h[:b] + h[k:]
        h = h.replace('../', '../out/OEBPS/')
        for r, x in enumerate((h, re.sub('<link[^>]*>', st, h))): p = f'{wd}/sim/{i}{r}.html'; open(p, 'w', encoding='utf8').write(re.sub(r'<\?xml.*?\?>', '', x)); J.append((i, r, p))
    def go(j):
        i, r, p = j; o = f'{wd}/sim/{i}{r}.png'
        with contextlib.suppress(sp.TimeoutExpired): sp.run([ch, *root, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--allow-file-access-from-files', f'--user-data-dir={wd}/sim/prof{i}{r}', '--window-size=560,1100', f'--screenshot={o}', 'file:///' + p], capture_output=True, timeout=30)
        return i, r, o
    S = Image.new('RGB', (570 * len(F), 2210), 'gray')
    with cf.ThreadPoolExecutor(4) as ex:
        for i, r, o in ex.map(go, J):
            if os.path.exists(o): S.paste(Image.open(o).convert('RGB'), (i * 570, r * 1110))
    k = sum(not os.path.exists(f'{wd}/sim/{i}{r}.png') for i, r, _ in J)
    S.save(f'{wd}/shots.png'); return f'screenshots: {wd}/shots.png  ({", ".join(F)})' + (f' | {k} of {len(J)} MISSING, the browser made no picture' if k else '')
jobs = [epubcheck, shots] + ([formulas_] if os.path.exists(f'{wd}/out/OEBPS/css/math.css') else []) + ([] if '--no-mobi' in sys.argv else [mobi_] if tools.calibre() else [lambda: 'mobi: skipped, Calibre is not installed (setup.sh --mobi adds it)'])
out = sys.stdout      # the mobi library redirects sys.stdout while it runs: print only when all jobs are done
with cf.ThreadPoolExecutor(4) as ex: R = [ex.submit(j) for j in jobs]
bad = 0
for r in R:
    try: t = r.result()
    except Exception as e: t = f'CHECK FAILED {type(e).__name__} {e}'
    bad |= 'CHECK FAILED' in t or 'MOBI FAILED' in t or 'ERROR' in t or 'FATAL' in t; print(t, file=out)
sys.exit(int(bad))
