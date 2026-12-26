"""Where the external tools are. Programs already installed on the computer win over our own copies.
  tools.py [java|calibre|epubcheck|browser]   print the path (exit 1 if missing); without an argument show everything"""
import sys, os, re, glob, shutil, subprocess as sp
WIN, MAC = os.name == 'nt', sys.platform == 'darwin'; HOME = os.path.expanduser('~')
T = os.environ.get('PDF_EBOOK_TOOLS') or os.path.join(os.environ['LOCALAPPDATA'] if WIN else f'{HOME}/.local/share', 'pdf-to-ebook-tools')
PF = [os.environ.get(k) for k in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA') if os.environ.get(k)]
APPS = ['/Applications', f'{HOME}/Applications'] if MAC else []
own = lambda p: next(iter(sorted(glob.glob(os.path.join(T, p)))), None)
def java():
    """Java 11 or newer (epubcheck 5 needs it)"""
    jh = os.environ.get('JAVA_HOME'); L = [jh and os.path.join(jh, 'bin', 'java.exe' if WIN else 'java'), shutil.which('java')]
    for r in PF: L += sorted(glob.glob(f'{r}/Java/*/bin/java.exe') + glob.glob(f'{r}/Eclipse Adoptium/*/bin/java.exe') + glob.glob(f'{r}/Microsoft/jdk*/bin/java.exe'), reverse=True)
    if MAC: G = [f'{r}/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/java' for r in ('', HOME)] + [f'{r}/opt/openjdk*/bin/java' for r in ('/opt/homebrew', '/usr/local')]      # /usr/bin/java is only a stub
    else: G = [] if WIN else ['/usr/lib/jvm/*/bin/java', '/opt/java/*/bin/java']
    for g in G: L += sorted(glob.glob(g), reverse=True)
    for j in L + [own('jdk*/bin/java.exe' if WIN else 'jdk*/Contents/Home/bin/java' if MAC else 'jdk*/bin/java')]:
        if not j or not os.path.exists(j): continue
        try: r = sp.run([j, '-version'], capture_output=True, text=True, errors='replace', timeout=20); m = re.search(r'version "(\d+)', r.stderr + r.stdout)
        except Exception: continue
        if m and int(m.group(1)) >= 11: return j      # Java 8 reports itself as 1.8
def calibre():
    L = [shutil.which('ebook-convert')] + [f'{r}/Calibre2/ebook-convert.exe' for r in PF] + [f'{r}/calibre.app/Contents/MacOS/ebook-convert' for r in APPS]
    L += [own('cal/PFiles64/Calibre2/ebook-convert.exe')] if WIN else [] if MAC else ['/opt/calibre/ebook-convert', f'{HOME}/calibre-bin/calibre/ebook-convert', own('calibre/ebook-convert')]
    return next((p for p in L if p and os.path.exists(p)), None)
def epubcheck(): return own('epubcheck*/epubcheck.jar')
def browser():
    """Chrome, Edge or Chromium, for the screenshots"""
    if WIN: L = [r'C:\Program Files\Google\Chrome\Application\chrome.exe', r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe', r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe']
    elif MAC: L = [f'{r}/{n}.app/Contents/MacOS/{n}' for n in ('Google Chrome', 'Microsoft Edge', 'Chromium') for r in APPS]
    else: L = [shutil.which(n) for n in ('google-chrome', 'google-chrome-stable', 'microsoft-edge', 'microsoft-edge-stable', 'chromium', 'chromium-browser')]
    return next((p for p in L if p and os.path.exists(p)), None)
if __name__ == '__main__':
    F = dict(java=java, calibre=calibre, epubcheck=epubcheck, browser=browser)
    if len(sys.argv) > 1: p = F[sys.argv[1]](); print(p or ''); sys.exit(not p)
    for k, f in F.items(): print(f'{k}:', f() or {'calibre': 'missing: EPUB only, no MOBI', 'browser': 'missing: no screenshots (install Chrome, Edge or Chromium)'}.get(k, 'missing'))
