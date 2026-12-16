#!/usr/bin/env python3
# =============================================================================
#  b l a c k h o l e   ·   OSINT / footprinting for Linux terminals
# =============================================================================
#  author : ziggurat
#  A Python successor to blackmole: domain, IP and email recon across free,
#  no-key sources, plus an animated black hole accretion disk in the banner.
#
#  Requires: python3 (stdlib only). Optional: dig/nslookup, whois, nmap, openssl.
#
#  Usage:
#    ./blackhole.py example.com          # domain recon
#    ./blackhole.py 1.2.3.4              # IP intel + port scan
#    ./blackhole.py user@example.com     # email intel
#    ./blackhole.py -deep t              # slower: more subdomains + ports
#    ./blackhole.py -nmap t              # use nmap instead of TCP connect
#    ./blackhole.py -json t              # dump raw JSON to ./bh-out/
#    ./blackhole.py -noanim t            # skip the animated banner
#    ./blackhole.py -batch list.txt      # scan many targets, write report
#    ./blackhole.py -h
#
#  Every source is free and keyless. Open the door named Leverage at the end.
#  ziggurat, 2026
# -----------------------------------------------------------------------------

import json
import math
import os
import random
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import datetime

# Windows consoles default to cp1252 and explode on box/emoji glyphs.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# =============================================================================
#  Terminal status and palette
# =============================================================================
NO_COLOR = not sys.stdout.isatty() or "NO_COLOR" in os.environ
TTY = sys.stdout.isatty()

def _c(code):
    return "" if NO_COLOR else f"\x1b[{code}m"

R = _c("1;31"); G = _c("1;32"); Y = _c("1;33"); B = _c("1;34")
M = _c("1;35"); C = _c("1;36"); W = _c("1;37"); DIM = _c("2"); BOLD = _c("1")
X = _c("0")

def _enc_ok(ch):
    enc = (sys.stdout.encoding or "utf-8")
    try:
        ch.encode(enc)
        return True
    except (UnicodeEncodeError, LookupError):
        return False

ARROW = "↗" if _enc_ok("↗") else "->"
DIAMOND = "◆" if _enc_ok("◆") else ">"
HDR = "══" if _enc_ok("═") else "=="
LOCK = "🔓" if _enc_ok("🔓") else "[!]"
BULLET = "·" if _enc_ok("·") else "."

def say(*a):
    print(" ".join(str(v) for v in a))

def head1(t):
    print(f"\n{C}{HDR} {t} {X}")

def ok(t):
    print(f"  {G}+{X} {t}")

def warn(t):
    print(f"  {Y}!{X} {t}")

def bad(t):
    print(f"  {R}-{X} {t}")

def kv(k, v):
    if v:
        print(f"  {W}{k:<18}{X} {v}")

def fatal(t):
    print(f"{R}[fatal]{X} {t}", file=sys.stderr)
    sys.exit(1)

def need(binname):
    return shutil.which(binname) is not None

# =============================================================================
#  The black hole  —  an animated accretion disk of ASCII starlight
# =============================================================================
#  Each frame is a sum over rings of a spinning disk seen at an angle.
#  Mass is pulled toward the hole; hot inner rings glow white, outer rings
#  red/amber. A photon ring hugs the event horizon and the far side of the
#  disk bends up over the top. Starfield and infalling matter in the back.
# -----------------------------------------------------------------------------

RAMP = " .:-=+*#%@"
DISK_GLYPH = "░▒▓█"

def _palette(t):
    """Color for a normalized temperature 0..1 — ember to white-hot."""
    if t < 0.18: return "\x1b[38;2;90;20;10m"
    if t < 0.34: return "\x1b[38;2;170;45;15m"
    if t < 0.50: return "\x1b[38;2;225;90;20m"
    if t < 0.66: return "\x1b[38;2;250;150;40m"
    if t < 0.80: return "\x1b[38;2;255;205;90m"
    if t < 0.92: return "\x1b[38;2;255;240;180m"
    return "\x1b[38;2;255;255;245m"

def _dim(color, k=0.45):
    m = re.match(r"\x1b\[38;2;(\d+);(\d+);(\d+)m", color)
    if not m:
        return color
    r, g, b = (int(int(x) * k) for x in m.groups())
    return f"\x1b[38;2;{r};{g};{b}m"

def blackhole_frame(w, h, t, seed=0, stars=None):
    """Render a single frame as a list of colored strings."""
    cx, cy = w / 2.0, h / 2.0
    # keep the hole itself round regardless of character aspect
    aspect = 0.5
    horizon = min(w, h) * 0.16
    disk_in, disk_out = horizon * 1.35, min(w, h) * 0.95
    tilt = 0.42          # squash the disk to fake an oblique view
    spin = t * 1.9
    rng = random.Random(seed)

    if stars is None:
        stars = []
        for _ in range(max(40, (w * h) // 70)):
            stars.append((rng.uniform(0, w), rng.uniform(0, h),
                          rng.uniform(0.15, 1.0), rng.random() * 6.28))

    grid = [[None] * w for _ in range(h)]
    depth = [[0.0] * w for _ in range(h)]

    def put(px, py, char, color, z):
        if 0 <= px < w and 0 <= py < h and z > depth[py][px]:
            depth[py][px] = z
            grid[py][px] = (char, color)

    # background: stars and slow infalling dust
    for sx, sy, sb, ph in stars:
        px, py = int(sx), int(sy)
        tw = 0.55 + 0.45 * math.sin(t * 2.4 + ph)
        ch = "." if sb < 0.6 else ("+" if sb < 0.85 else "*")
        g = int(120 * sb * tw) + 40
        put(px, py, ch, f"\x1b[38;2;{g};{g};{min(255, g + 25)}m", 0.01)

    for a, r0, ph in ((i * 2.39996, (i * 7) % 23 + 6, i) for i in range(28)):
        rr = r0 + ((t * 9 + ph) % 26)
        ang = a + t * 0.5
        x = cx + math.cos(ang) * rr * 1.4
        y = cy + math.sin(ang) * rr * aspect
        if math.hypot((x - cx) / aspect, y - cy) < horizon:
            continue
        put(int(x), int(y), "·", "\x1b[38;2;120;120;160m", 0.2)

    # accretion disk — rings from outside inward
    ring = disk_out
    while ring > disk_in:
        norm = (ring - disk_in) / max(1.0, disk_out - disk_in)
        heat = 1.0 - norm
        n = max(18, int(ring * 2.4))
        base = ring * 0.09
        for i in range(n):
            ang = (i / n) * math.tau
            turb = 0.72 + 0.28 * math.sin(ang * 5 + ring * 0.7 - t * 3.1) \
                   * math.cos(ang * 2 - t * 1.4)
            rr = ring * turb
            x = cx + math.cos(ang - spin * (1.0 / (norm + 0.35))) * rr
            y = cy + math.sin(ang - spin * (1.0 / (norm + 0.35))) * rr * tilt
            d = math.hypot((x - cx) / aspect, y - cy)
            if d < horizon * 1.02:
                continue
            # Doppler: left side swings toward us and burns brighter
            dop = 0.55 + 0.45 * (0.5 - (x - cx) / (w * 0.9))
            heat2 = max(0.0, min(1.0, heat * turb * dop))
            col = _palette(heat2)
            if y < cy:                       # far side is dimmed
                col = _dim(col, 0.55)
            ch = DISK_GLYPH[min(3, int(heat2 * 4))]
            put(int(x), int(y), ch, col, 0.4 + heat * 0.5)
        ring -= 1

    # photon ring
    steps = max(60, int(horizon * 8))
    for i in range(steps):
        ang = (i / steps) * math.tau
        for band, col, z in ((1.0, "\x1b[38;2;255;220;150m", 0.95),
                             (1.28, "\x1b[38;2;255;140;60m", 0.9)):
            x = cx + math.cos(ang) * horizon * band
            y = cy + math.sin(ang) * horizon * band * (0.55 + 0.45 * abs(math.sin(ang)))
            put(int(x), int(y), "·" if band > 1 else "░", col, z)

    # event horizon: pure void, with a faint rim
    for y in range(int(cy - horizon / aspect) - 1, int(cy + horizon / aspect) + 2):
        for x in range(int(cx - horizon) - 1, int(cx + horizon) + 2):
            d = math.hypot((x - cx) / aspect, y - cy)
            if d < horizon:
                grid[y][x] = (" ", "\x1b[38;2;0;0;0m")
                depth[y][x] = 9.9
            elif d < horizon + 0.9:
                grid[y][x] = ("█", "\x1b[38;2;250;180;90m")
                depth[y][x] = 9.5

    lines = []
    for row in grid:
        out, cur = [], ""
        for cell in row:
            if cell is None:
                out.append(f"{cur} "); cur = ""
            else:
                ch, col = cell
                if col != cur:
                    out.append(col); cur = col
                out.append(ch)
        out.append(X)
        lines.append("".join(out))
    return lines

# =============================================================================
#  Browser launcher
# =============================================================================
ABROWSER = True

def open_url(url):
    """Open a URL in the default browser. Returns True on success."""
    try:
        if shutil.which("cmd.exe") or sys.platform.startswith("win"):
            subprocess.Popen(["cmd.exe", "/c", "start", "", url],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("wslview"):
            subprocess.Popen(["wslview", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("sensible-browser"):
            subprocess.Popen(["sensible-browser", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            return False
        time.sleep(0.2)
        return True
    except Exception:
        return False

def browser_targets(name, handle=""):
    """Search / profile URLs for a person."""
    n = urllib.parse.quote_plus(name)
    h = (handle or name).strip().lstrip("@").split()[0] or name
    q = urllib.parse.quote(h)
    return [
        ("Google", f"https://www.google.com/search?q={n}"),
        ("Google Images", f"https://www.google.com/search?tbm=isch&q={n}"),
        ("Google news", f"https://news.google.com/search?q={n}"),
        ("Bing", f"https://www.bing.com/search?q={n}"),
        ("DuckDuckGo", f"https://duckduckgo.com/?q={n}"),
        ("Google social-dork", f"https://www.google.com/search?q={n}+(site%3Atwitter.com+OR+site%3Ainstagram.com+OR+site%3Afacebook.com+OR+site%3Atiktok.com)"),
        ("Google files-dork", f"https://www.google.com/search?q={n}+(filetype%3Apdf+OR+filetype%3Adoc+OR+filetype%3Appt)"),
        ("Google fact-dork", f"https://www.google.com/search?q=%22{n}%22+(email+OR+phone+OR+address+OR+DOB)"),
        ("X / Twitter", f"https://x.com/search?q={q}&f=user"),
        ("Instagram", f"https://www.instagram.com/{q}/"),
        ("Facebook", f"https://www.facebook.com/search/top?q={n}"),
        ("TikTok", f"https://www.tiktok.com/search/user?q={n}"),
        ("LinkedIn", f"https://www.linkedin.com/search/results/all/?keywords={n}"),
        ("Reddit", f"https://www.reddit.com/search/?q={n}"),
        ("YouTube", f"https://www.youtube.com/results?search_query={n}"),
        ("GitHub", f"https://github.com/search?q={q}&type=users"),
        ("Namechk", f"https://namechk.com/{q}"),
        ("WhatsMyName", f"https://whatsmyname.app/?q={q}"),
        ("Wayback Machine", f"https://web.archive.org/web/*/{q}*"),
        ("Yandex Images (faces)", f"https://yandex.com/images/search?text={n}"),
        ("Wikipedia", f"https://en.wikipedia.org/w/index.php?search={n}"),
        ("IMDb", f"https://www.imdb.com/find/?q={n}"),
        ("Wikidata", f"https://www.wikidata.org/w/index.php?search={n}"),
        ("Epieos", "https://epieos.com/"),
        ("Have I Been Pwned", "https://haveibeenpwned.com/"),
    ]

def batch_open(links, label):
    head1(f"Opening browser · {label}")
    opened = 0
    for nm, url in links:
        if open_url(url):
            print(f"  {G}{ARROW}{X} {nm:<28} {DIM}{url}{X}")
            opened += 1
        else:
            print(f"  {Y}×{X} {nm:<28} {DIM}{url}{X}")
    if not opened:
        warn("no browser launcher — copy the URLs above")

# =============================================================================
#  People module
# =============================================================================
def mod_person(query, handle=""):
    name = query.strip()
    h = (handle or name).strip().lstrip("@").split()[0]
    head1(f"Person '{name}'" + (f" @{h}" if handle else ""))

    head1("Handle footprint")
    hits = 0
    for svc, url in (("github", f"https://github.com/{h}"),
                     ("keybase", f"https://keybase.io/{h}"),
                     ("instagram", f"https://www.instagram.com/{h}/"),
                     ("tiktok", f"https://www.tiktok.com/@{h}")):
        st, _, _ = req(url, raw=True, timeout=8)
        if st in (200, 301, 302):
            ok(f"{svc}: {url}")
            hits += 1
    if not hits:
        warn("no handle hits — try the browser searches")

    gh = req_json(f"https://api.github.com/users/{h}")
    if gh and gh.get("login"):
        head1("GitHub profile")
        for f in ("name", "company", "location", "bio", "blog",
                  "twitter_username", "public_repos", "created_at"):
            kv(f, gh.get(f))
    kb = req_json(f"https://keybase.io/_/api/1.0/user/lookup.json?usernames={h}")
    if kb and kb.get("them") and kb["them"][0]:
        p = kb["them"][0].get("profile") or {}
        head1("Keybase profile")
        for f in ("full_name", "location", "bio", "website"):
            kv(f, p.get(f))

    links = browser_targets(name, handle)
    if ABROWSER:
        batch_open(links, f"search '{name}'")
    else:
        head1("Search links")
        for nm, u in links:
            print(f"  {nm:<28} {DIM}{u}{X}")
    print(f"\n  {DIM}Tip: Yandex/TinEye tabs for image matches, Wayback for history.{X}")

# =============================================================================
#  Black hole renderer
# =============================================================================
def animate(seconds=3.2, fps=18, seed=7):
    if NO_COLOR or not TTY:
        for line in blackhole_frame(64, 26, 0.0, seed):
            print(line)
        return
    try:
        cols, rows = shutil.get_terminal_size((80, 24))
    except OSError:
        cols, rows = 80, 24
    w = max(34, min(cols, 110))
    h = max(12, min(rows - 6, 34))
    frames = max(1, int(seconds * fps))
    print("\x1b[2J\x1b[?25l", end="")
    try:
        for f in range(frames):
            print("\x1b[H", end="")
            print("\n".join(blackhole_frame(w, h, f / fps, seed)))
            sys.stdout.flush()
            time.sleep(1.0 / fps)
    except KeyboardInterrupt:
        pass
    finally:
        print("\x1b[?25h", end="")

HELP = r"""
  b l a c k h o l e  — OSINT / footprinting for Linux terminals
  author: ziggurat
  Requires python3. Optional: dig/nslookup, whois, nmap, openssl.

  ./blackhole.py                     interactive menu
  ./blackhole.py -p "Tom Hanks"      person / celebrity footprint + browser
  ./blackhole.py example.com          domain recon
  ./blackhole.py 1.2.3.4              IP intel + port scan
  ./blackhole.py user@example.com     email intel
  ./blackhole.py -deep t              more subdomains + ports
  ./blackhole.py -nmap t              use nmap instead of TCP connect
  ./blackhole.py -json t              dump raw JSON to ./bh-out/
  ./blackhole.py -noanim t            skip the animated banner
  ./blackhole.py -batch list.txt      scan many targets from a file
  ./blackhole.py -nobrowser t         don't launch a browser
  ./blackhole.py -h                   this text
"""

TITLE = r"""
   ___ _            _      _           _
  | _ ) |__ _ ___| |__  | |_  ___  | | ___  ___
  | _ \ '_ \ / __| '_ \ | ' \/ _ \ | |/ _ \/ -_)
  |___/_.__/_\___|_.__/ |_||_\___/_|_|\___/\___|
"""

# =============================================================================
#  HTTP plumbing
# =============================================================================
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120 Safari/537.36")
TIMEOUT = 20

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

_ssl = ssl.create_default_context()
_ssl.check_hostname = False
_ssl.verify_mode = ssl.CERT_NONE
_https = urllib.request.HTTPSHandler(context=_ssl)
_opener = urllib.request.build_opener(_https)
_noredir = urllib.request.build_opener(_https, _NoRedirect)

def req(url, headers=None, follow=True, timeout=TIMEOUT, raw=False):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, headers=h)
    op = _opener if follow else _noredir
    try:
        with op.open(r, timeout=timeout) as resp:
            body = resp.read(1_500_000)
            if raw:
                return resp.status, dict(resp.headers), body
            return body.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if raw:
            return e.code, dict(e.headers), e.read()
        try:
            return e.read().decode("utf-8", "replace")
        except Exception:
            return ""
    except Exception:
        return (0, {}, b"") if raw else ""

def req_json(url, headers=None):
    try:
        body = req(url, headers)
        if DUMP:
            os.makedirs(OUTDIR, exist_ok=True)
            name = re.sub(r"[^A-Za-z0-9]+", "_", url)[-120:]
            with open(os.path.join(OUTDIR, name + ".json"), "w") as f:
                f.write(body or "")
        return json.loads(body or "null")
    except (ValueError, TypeError):
        return None

def doh(name, rtype):
    """DNS over Cloudflare's JSON API. Only answered data, never errors."""
    q = urllib.parse.quote(name)
    d = req_json(f"https://cloudflare-dns.com/dns-query?name={q}&type={rtype}",
                 {"accept": "application/dns-json"}) or {}
    return [a.get("data", "") for a in d.get("Answer", [])
            if a.get("type") in (1, 28, 5, 12, 15, 16)]

def a_records(name):
    return [ip for ip in doh(name, "A") if is_ip(ip)]

def ptr(ip):
    r = doh(".".join(reversed(ip.split("."))) + ".in-addr.arpa", "PTR")
    if not r and need("dig"):
        r = subprocess.run(["dig", "+short", "-x", ip], capture_output=True,
                           text=True).stdout.split()
    return [x.rstrip(".") for x in r if x.strip()]

# =============================================================================
#  Target classification
# =============================================================================
_IPV4 = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")
_DOMAIN = re.compile(r"^([A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}$")

def is_ip(s):
    m = _IPV4.match(s)
    return bool(m) and all(int(g) <= 255 for g in m.groups())

def is_ipv6(s):
    return ":" in s and s.count(":") >= 2

def is_domain(s):
    return bool(_DOMAIN.match(s))

def is_email(s):
    return "@" in s and "." in s.split("@", 1)[1]

# =============================================================================
#  Port table and service intelligence
# =============================================================================
SVC = {
    21: ("ftp", "FTPS/FTP — check anonymous login:  ftp {t}"),
    22: ("ssh", "SSH — password reuse, leaked keys, keyed-in brute force"),
    23: ("telnet", "Telnet — plaintext creds on the wire"),
    25: ("smtp", "SMTP — open relay? user enumeration via VRFY"),
    53: ("dns", "DNS — zone transfer: dig AXFR {t}"),
    80: ("http", "HTTP — inspect app, admin paths, tech banner"),
    110: ("pop3", "POP3 — plaintext mail"),
    143: ("imap", "IMAP — plaintext mail"),
    443: ("https", "HTTPS — TLS/SNI, cert subject, version leaks"),
    445: ("smb", "SMB — share listing, EternalBlue on old builds"),
    873: ("rsync", "rsync — often world-readable: rsync {t}::"),
    993: ("imaps", "IMAPS"),
    995: ("pop3s", "POP3S"),
    1433: ("mssql", "MSSQL — sa/blank"),
    1521: ("oracle", "Oracle listener — SID enumeration"),
    2049: ("nfs", "NFS — mount {t}:/ (showmount -e)"),
    2375: ("docker🔓", "Docker API unauth — RCE: docker -H tcp://{t}:2375 ps"),
    2376: ("docker-tls", "Docker TLS API"),
    3000: ("node", "Node/dev app"),
    3306: ("mysql🔓", "MySQL — try root/root or root/blank"),
    3389: ("rdp", "RDP — BlueKeep, credential spray"),
    4444: ("shell", "Metasploit-ish listener port"),
    5000: ("upnp", "UPnP / app"),
    5432: ("pgsql🔓", "Postgres — try postgres/postgres"),
    5601: ("kibana", "Kibana — often unauth, index browsing"),
    5900: ("vnc🔓", "VNC — frequently no auth"),
    6379: ("redis🔓", "Redis — redis-cli -h {t} ping"),
    7001: ("weblogic", "WebLogic — deser RCEs"),
    8000: ("http-alt", "Alt HTTP app"),
    8008: ("http-alt", "Alt HTTP app"),
    8080: ("http-alt", "Alt HTTP / proxy"),
    8081: ("http-alt", "Alt HTTP app"),
    8443: ("https-alt", "Alt HTTPS"),
    8888: ("http-alt", "Alt HTTP app"),
    9000: ("http", "HTTP app / PHP-FPM"),
    9090: ("cockpit", "Cockpit / Prometheus"),
    9200: ("elastic🔓", "Elasticsearch — curl {t}:9200/_cat/indices?v"),
    9300: ("elastic-tx", "Elasticsearch transport"),
    10000: ("webmin", "Webmin — version RCEs"),
    11211: ("memcached", "Memcached — stats / dump"),
    27017: ("mongo🔓", "Mongo — mongo --host {t} --eval 'db.adminCommand({listDatabases:1})'"),
}
COMMON = sorted(SVC)
BIG = list(range(1, 1025))
HTTP_PORTS = {80, 443, 8000, 8008, 8080, 8081, 8443, 8888, 9000}

# =============================================================================
#  Scanner
# =============================================================================
def _probe(ip, p):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(2.5)
    try:
        return p if s.connect_ex((ip, p)) == 0 else None
    except OSError:
        return None
    finally:
        s.close()

def scan_connect(ip, ports):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(96, len(ports) or 1)) as ex:
        return sorted(p for p in ex.map(lambda p: _probe(ip, p), ports) if p)

def scan_nmap(ip, ports):
    plist = ",".join(str(p) for p in ports)
    try:
        out = subprocess.run(["nmap", "-Pn", "-T4", "--open", "-p", plist, ip],
                             capture_output=True, text=True, timeout=900).stdout
    except Exception:
        return scan_connect(ip, ports)
    found = []
    for line in out.splitlines():
        m = re.match(r"^(\d+)/tcp\s+open", line)
        if m:
            found.append(int(m.group(1)))
    return found

def _der_meta(der):
    """Pull subject/issuer/dates out of a DER cert without extra libs."""
    out = {}
    if not der:
        return out
    try:
        pem = ssl.DER_cert_to_PEM_cert(der)
        import tempfile as _tf
        with _tf.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
            f.write(pem); path = f.name
        r = subprocess.run(["openssl", "x509", "-noout", "-subject", "-issuer", "-enddate", "-in", path],
                           capture_output=True, text=True, timeout=5)
        os.unlink(path)
        for line in r.stdout.splitlines():
            k, _, v = line.partition("=")
            k = k.strip().lower()
            if k in ("subject", "issuer", "notafter"):
                out[k] = v.strip()[:140]
    except Exception:
        pass
    return out

def http_probe(ip, port, sni=None):
    scheme = "https" if port in (443, 8443) else "http"
    url = f"{scheme}://{ip}:{port}/"
    if scheme == "https":
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with socket.create_connection((ip, port), timeout=5) as s:
                with ctx.wrap_socket(s, server_hostname=sni or None) as t:
                    der = t.getpeercert(binary_form=True)
                    ver = t.version()
                    cert = _der_meta(der)
            kv("  tls", ver or "?")
            if cert.get("subject"):
                kv("  cert-subject", cert["subject"])
            if cert.get("issuer"):
                kv("  cert-issuer", cert["issuer"])
            if cert.get("notafter"):
                kv("  cert-notafter", cert["notafter"])
        except Exception as e:
            warn(f"tls: {type(e).__name__}")
    status, headers, body = req(url, raw=True, timeout=6)
    if not status:
        return
    text = body[:200_000].decode("utf-8", "replace")
    title = re.search(r"<title[^>]*>([^<]{0,120})", text, re.I)
    kv(f"  {ARROW} {scheme}:{port}", f"HTTP {status}" + (f" · {title.group(1).strip()}" if title else ""))
    lh = {k.lower(): v for k, v in headers.items()}
    if lh.get("server"):
        kv("  server", lh["server"])
    if "x-powered-by" in lh:
        kv("  powered", lh["x-powered-by"])
    if lh.get("via") or lh.get("cf-ray"):
        kv("  edge", lh.get("via") or "cloudflare")
    if scheme == "https" and not lh.get("strict-transport-security"):
        warn("no HSTS")
    if not (lh.get("x-frame-options") or lh.get("content-security-policy")):
        warn("no CSP/XFO (clickjacking)")
    for pat, label in (("wp-admin", "WordPress"), ("wp-content", "WordPress"),
                       ("/login", "login form"), ("drupal", "Drupal"),
                       ("__NEXT_DATA__", "Next.js"), ("csrf", "CSRF token")):
        if pat in text.lower():
            kv("  stack", label)

def report_ports(ip, found, target, sni=None):
    if not found:
        warn("no open ports in the scanned set")
        return
    for p in sorted(found):
        svc, hint = SVC.get(p, ("unknown", "unknown service"))
        mark = "🔓" in svc
        (bad if mark else ok)(f"open {p}/{svc.replace('🔓','')}" + ("  <= attack surface" if mark else ""))
        if p in HTTP_PORTS:
            http_probe(ip, p, sni)
    print(f"\n  {DIM}hints{X}")
    for p in sorted(found):
        if p in SVC and ("🔓" in SVC[p][0] or p in (21, 22, 53)):
            print(f"    {Y}·{X} {SVC[p][1].format(t=target)}")

# =============================================================================
#  Domain recon
# =============================================================================
def mod_domain(d):
    head1("WHOIS / RDAP")
    rd = req_json(f"https://rdap.org/domain/{d}")
    if rd and rd.get("ldhName"):
        reg = next((x[3] for e in rd.get("entities", [])
                    if "registrar" in e.get("roles", [])
                    for x in e.get("vcardArray", [[], []])[1]
                    if x[0] == "fn"), "-")
        ev = {e["eventAction"]: e["eventDate"] for e in rd.get("events", [])}
        kv("registrar", reg)
        kv("created", ev.get("registration", "-"))
        kv("expires", ev.get("expiration", "-"))
        kv("status", ", ".join(rd.get("status", [])))
        kv("nameservers", ", ".join(n.get("ldhName", "") for n in rd.get("nameservers", [])))
        if need("whois"):
            out = subprocess.run(["whois", d], capture_output=True, text=True).stdout
            for line in out.splitlines()[:40]:
                if re.search(r"(?i)registrar|creation|expiry|updated", line):
                    print(f"  {DIM}{line.strip()}{X}")
    else:
        warn("no RDAP record")

    head1("DNS")
    for label in ("A", "AAAA", "CNAME", "MX", "TXT", "NS"):
        vals = doh(d, label)
        if vals:
            kv(label, ", ".join(vals)[:400])

    head1("Email posture")
    vals = " ".join(doh(d, "TXT"))
    if "v=spf1" in vals:
        m = re.search(r"v=spf1[^\"]*", vals)
        kv("spf", m.group(0) if m else "present")
        if re.search(r"[~-]all", vals):
            ok("SPF enforces")
        else:
            warn("SPF permissive")
    else:
        warn("no SPF")
    ok("DMARC present") if any("v=DMARC1" in x for x in doh(f"_dmarc.{d}", "TXT")) else warn("no DMARC")
    dk = any("v=DKIM1" in x for s in ("default", "google") for x in doh(f"{s}._domainkey.{d}", "TXT"))
    ok("DKIM present") if dk else warn("no DKIM (common selectors)")

    head1("Subdomains (crt.sh)")
    raw = req(f"https://crt.sh/?q=%25.{d}&output=json")
    subs = set()
    try:
        for row in json.loads(raw or "[]"):
            for n in row.get("name_value", "").splitlines():
                n = n.strip().lower().replace("*.", "")
                if n and "@" not in n:
                    subs.add(n)
    except (ValueError, AttributeError):
        pass
    if not subs:
        warn("none")
    else:
        for s in sorted(subs)[: (400 if DEEP else 120)]:
            print(f"  {s}")
        issuers = {}
        try:
            for row in json.loads(raw or "[]"):
                issuers[row.get("issuer_name", "?")] = issuers.get(row.get("issuer_name", "?"), 0) + 1
        except ValueError:
            pass
        head1("Certificate issuers")
        for k, v in sorted(issuers.items(), key=lambda x: -x[1])[:8]:
            kv(str(v), k[:90])

    head1("Known-host resolution")
    hosts = [d] + sorted(subs)[:60]
    ipmap = {}
    for s in hosts:
        for ip in a_records(s)[:2]:
            ipmap.setdefault(ip, []).append(s)
    for ip, hs in list(ipmap.items())[:20]:
        ok(f"{ip} ← {', '.join(hs[:3])}")

    ip = (a_records(d) or [None])[0] or next(iter(ipmap), None)
    if ip:
        scan_block(ip, d, d)

# =============================================================================
#  IP recon
# =============================================================================
def mod_ip(ip):
    head1("Geo / ASN / ownership")
    g = req_json(f"http://ip-api.com/json/{ip}?fields=status,message,country,regionName,city,"
                 "zip,lat,lon,timezone,isp,org,as,asname,reverse,mobile,proxy,hosting")
    if g and g.get("status") == "success":
        for f in ("country", "regionName", "city", "zip", "lat", "lon", "timezone",
                  "isp", "org", "as", "asname", "reverse", "mobile", "proxy", "hosting"):
            kv(f, g.get(f))
    else:
        warn((g or {}).get("message", "no geo"))

    head1("RDAP")
    rd = req_json(f"https://rdap.org/ip/{ip}")
    if rd and rd.get("handle"):
        kv("network", rd.get("name") or rd["handle"])
        kv("range", f"{rd.get('startAddress')} - {rd.get('endAddress')}")
        kv("country", rd.get("country", "-"))

    head1("Reverse DNS")
    r = ptr(ip)
    (ok(", ".join(r)) if r else warn("none"))

    head1("Shodan InternetDB (ports, hostnames, CVEs)")
    s = req_json(f"https://internetdb.shodan.io/{ip}")
    if s and s.get("ports") is not None:
        kv("ports", ",".join(map(str, s.get("ports", []))))
        kv("hostnames", ",".join(s.get("hostnames", [])))
        kv("cpes", ",".join(s.get("cpes", [])))
        for cve in s.get("vulns", []):
            bad(f"CVE {cve}")
    else:
        warn("none")

    scan_block(ip, ip)

def scan_block(ip, label, sni=None):
    head1(f"Port scan {ip}")
    ports = COMMON + (BIG if DEEP else [])
    if USE_NMAP and need("nmap"):
        ok("using nmap")
        found = scan_nmap(ip, ports)
    else:
        found = scan_connect(ip, ports)
    report_ports(ip, found, label, sni)
    return found

# =============================================================================
#  Email recon
# =============================================================================
def mod_email(addr):
    user, _, dom = addr.partition("@")
    head1(f"Email {addr}")
    kv("local", user)
    kv("domain", dom)

    head1("Mail records")
    for r in doh(dom, "MX"):
        print(f"  {r}")
    head1("Deliverability posture")
    vals = " ".join(doh(dom, "TXT"))
    (ok("SPF present") if "v=spf1" in vals else warn("no SPF"))
    (ok("DMARC present") if any("v=DMARC1" in x for x in doh(f"_dmarc.{dom}", "TXT")) else warn("no DMARC"))
    (ok("DKIM present") if any("v=DKIM1" in x for x in doh(f"default._domainkey.{dom}", "TXT")) else warn("no DKIM"))

    import hashlib
    h = hashlib.sha256(addr.lower().encode()).hexdigest()
    head1("Gravatar")
    url = f"https://www.gravatar.com/avatar/{h}?d=404"
    st, _, _ = req(url, raw=True, timeout=8)
    (ok(url) if st == 200 else warn("no avatar"))

    head1("Accounts")
    gh = req_json(f"https://api.github.com/users/{user}")
    if gh and gh.get("login"):
        ok(f"github · {gh.get('html_url')} · name={gh.get('name')} · repos={gh.get('public_repos')}")
        if gh.get("email"):
            kv("public email", gh["email"])
    else:
        warn(f"no github user '{user}'")
    kb = req_json(f"https://keybase.io/_/api/1.0/user/lookup.json?usernames={user}")
    if kb and kb.get("them") and kb["them"][0]:
        t = kb["them"][0]
        ok(f"keybase · https://keybase.io/{user} · {(t.get('profile') or {}).get('full_name', '')}")
    else:
        warn("no keybase")
    for s in ("hackerone", "twitter", "reddit"):
        st, _, _ = req(f"https://{s}.com/{user}", raw=True, timeout=8)
        (ok(f"{s}: exists ({st})") if st in (200, 301, 302, 403) else warn(f"no {s}"))

    head1("Domain surface")
    ip = (a_records(dom) or [None])[0]
    if ip:
        kv("A", ip)
        scan_block(ip, dom, dom)
    else:
        warn("domain has no A record")

# =============================================================================
#  Main
# =============================================================================
DEEP = False
USE_NMAP = False
DUMP = False
ANIM = True
BATCH = None
OUTDIR = None

MENU = r"""
  [1] Person / celebrity    socials + footprint, opens browser searches
  [2] Domain                RDAP, DNS, subdomains, scan
  [3] IP address            geo, ASN, CVEs, scan
  [4] Email                 mail records, accounts, domain surface
  [5] Batch file            run a list of targets
  [6] Toggle browser        [{b}]
  [7] Toggle deep mode      [{d}]
  [8] Toggle nmap           [{n}]
  [q] Quit
"""

def menu():
    global ABROWSER, DEEP, USE_NMAP
    while True:
        print(MENU.format(b="on" if ABROWSER else "off",
                          d="on" if DEEP else "off",
                          n="on" if USE_NMAP else "off"))
        try:
            c = input(f"{Y}choose>{X} ").strip().lower()
        except EOFError:
            return
        if c in ("q", "quit", "exit"):
            return
        if c == "6": ABROWSER = not ABROWSER; continue
        if c == "7": DEEP = not DEEP; continue
        if c == "8": USE_NMAP = not USE_NMAP; continue
        if c == "1":
            name = input("  person name: ").strip()
            if not name:
                continue
            handle = input("  handle / username (blank = use name): ").strip()
            print(f"\n{M}{DIAMOND} {name}{X}")
            t0 = time.time()
            try:
                mod_person(name, handle)
            except Exception as e:
                warn(f"{type(e).__name__}: {e}")
            print(f"\n{G}Done in {time.time()-t0:.1f}s.{X}\n")
        elif c in ("2", "3", "4"):
            label = {"2": "domain", "3": "ip", "4": "email"}[c]
            t = input(f"  {label}: ").strip()
            if not t:
                continue
            print(f"\n{M}{DIAMOND} {t}{X}")
            try:
                run(t)
            except Exception as e:
                warn(f"{type(e).__name__}: {e}")
        elif c == "5":
            f = input("  batch file path: ").strip()
            if not f:
                continue
            try:
                targets = [l.strip() for l in open(f) if l.strip() and not l.startswith("#")]
            except OSError as e:
                warn(str(e)); continue
            for t in targets:
                print(f"\n{M}==== {t} ===={X}")
                try:
                    run(t)
                except Exception as e:
                    warn(f"{type(e).__name__}: {e}")
        else:
            warn("pick 1-8 or q")

def banner():
    if ANIM and TTY and not NO_COLOR:
        animate()
        print(f"{M}{TITLE}{X}{DIM}  by ziggurat · osint black hole{X}")
    else:
        print(f"{M}{TITLE}{X}{DIM}  by ziggurat · osint black hole{X}")

def run(target):
    t0 = time.time()
    t = target.strip()
    if is_ip(t):
        mod_ip(t)
    elif is_email(t):
        mod_email(t)
    elif is_domain(re.sub(r"^https?://", "", t).split("/")[0].split(":")[0]):
        mod_domain(re.sub(r"^https?://", "", t).split("/")[0].split(":")[0].lower())
    else:
        # free text -> treat as a person
        mod_person(t)
    print(f"\n{G}Done in {time.time()-t0:.1f}s.{X} "
          f"{Y}Add Shodan/Censys/VT/HIBP keys for depth.{X}\n")

def main(argv):
    global DEEP, USE_NMAP, DUMP, ANIM, BATCH, OUTDIR, ABROWSER
    target = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "-deep": DEEP = True
        elif a == "-nmap": USE_NMAP = True
        elif a == "-json":
            DUMP = True
            OUTDIR = os.path.join(".", "bh-out", time.strftime("%Y%m%d-%H%M%S"))
        elif a == "-noanim": ANIM = False
        elif a in ("-nobrowser", "--nobrowser"): ABROWSER = False
        elif a in ("-person", "-p"):
            i += 1; BATCH = ("person", argv[i])
        elif a in ("-h", "--help"):
            print(HELP)
            return
        elif a == "-batch":
            i += 1; BATCH = ("batch", argv[i])
        else: target = a
        i += 1

    if BATCH and BATCH[0] == "person":
        banner()
        mod_person(BATCH[1])
        return
    if BATCH and BATCH[0] == "batch":
        try:
            targets = [l.strip() for l in open(BATCH[1]) if l.strip() and not l.startswith("#")]
        except OSError as e:
            fatal(f"cannot read {BATCH[1]}: {e}")
        banner()
        for t in targets:
            print(f"\n{M}==== {t} ===={X}")
            run(t)
        return

    banner()
    if target:
        print(f"  target : {Y}{target}{X}")
        run(target)
    else:
        menu()

if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        print(f"\n{Y}interrupted{X}")
