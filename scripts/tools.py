"""Where the external tools are. Programs already installed on the computer win over our own copies.
  tools.py [java|calibre|epubcheck]   print the path (exit 1 if missing); without an argument show everything"""
import sys, os, re, glob, shutil, subprocess as sp
T = os.environ.get('PDF_EBOOK_TOOLS') or os.path.join(os.environ['LOCALAPPDATA'], 'pdf-to-ebook-tools')
PF = [os.environ.get(k) for k in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA') if os.environ.get(k)]
own = lambda p: next(iter(sorted(glob.glob(os.path.join(T, p)))), None)
def java():
    """Java 11 or newer (epubcheck 5 needs it)"""
    jh = os.environ.get('JAVA_HOME'); L = [jh and os.path.join(jh, 'bin', 'java.exe'), shutil.which('java')]
    for r in PF: L += sorted(glob.glob(f'{r}/Java/*/bin/java.exe') + glob.glob(f'{r}/Eclipse Adoptium/*/bin/java.exe') + glob.glob(f'{r}/Microsoft/jdk*/bin/java.exe'), reverse=True)
    for j in L + [own('jdk*/bin/java.exe')]:
        if not j or not os.path.exists(j): continue
        try: r = sp.run([j, '-version'], capture_output=True, text=True, errors='replace', timeout=20); m = re.search(r'version "(\d+)', r.stderr + r.stdout)
        except Exception: continue
        if m and int(m.group(1)) >= 11: return j      # Java 8 reports itself as 1.8
def calibre():
    L = [shutil.which('ebook-convert')] + [f'{r}/Calibre2/ebook-convert.exe' for r in PF] + [own('cal/PFiles64/Calibre2/ebook-convert.exe')]
    return next((p for p in L if p and os.path.exists(p)), None)
def epubcheck(): return own('epubcheck*/epubcheck.jar')
if __name__ == '__main__':
    F = dict(java=java, calibre=calibre, epubcheck=epubcheck)
    if len(sys.argv) > 1: p = F[sys.argv[1]](); print(p or ''); sys.exit(not p)
    for k, f in F.items(): print(f'{k}:', f() or ('missing: EPUB only, no MOBI' if k == 'calibre' else 'missing'))
