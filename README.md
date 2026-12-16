# blackhole

An OSINT and footprinting tool for Linux terminals. Give it a domain, an IP, an email or a person and it walks the whole surface from one numbered menu.

Written by ziggurat.

<img width="884" height="489" alt="blackhole" src="https://github.com/user-attachments/assets/31502fb5-4d6e-4cb1-aa6c-69e384faef4b" />


The banner is a live black hole: a spinning accretion disk, a photon ring, and a void that eats the middle of your terminal. It animates for a few seconds on launch.

## Why

Most recon means ten tabs, ten CLI tools and a notebook. This is one menu, one screen of results, and a hints section that says which open service is the soft one.

Every source is free and needs no API key.

## Requirements

- Python 3.8+
- Linux, macOS or Windows (Git Bash / WSL)
- Nothing else. Standard library only.

Optional, picked up if present:

- `dig` or `nslookup` for local reverse DNS
- `whois` for raw registry output
- `nmap` for faster scanning (`-nmap` or menu toggle)
- `openssl` for certificate parsing

## Install

```bash
git clone <your-repo-url> blackhole
cd blackhole
chmod +x blackhole.py
./blackhole.py
```

Or just download `blackhole.py` and run `python3 blackhole.py`.

## Usage

Bare launch opens the menu:

```
[1] Person / celebrity    socials + footprint, opens browser searches
[2] Domain                RDAP, DNS, subdomains, scan
[3] IP address            geo, ASN, CVEs, scan
[4] Email                 mail records, accounts, domain surface
[5] Batch file            run a list of targets
[6] Toggle browser        [on]
[7] Toggle deep mode      [off]
[8] Toggle nmap           [off]
[q] Quit
```

Direct flags work too:

```bash
./blackhole.py example.com            # domain recon
./blackhole.py 1.2.3.4                # IP intel + port scan
./blackhole.py user@example.com       # email intel
./blackhole.py -p "Tom Hanks"         # person footprint
./blackhole.py -batch targets.txt     # many targets
./blackhole.py -deep -json 1.2.3.4    # slower, keeps raw JSON
./blackhole.py -nobrowser example.com # don't open tabs
```

Anything that is not an IP, an email or a domain is treated as a person name.

## Modes

### Domain

- RDAP / whois: registrar, creation and expiry dates, status flags, nameservers
- DNS: A, AAAA, CNAME, MX, TXT, NS
- SPF, DMARC and DKIM posture, with permissive SPF flagged
- Subdomains from certificate transparency (crt.sh), plus certificate issuers
- Host to IP mapping
- Port scan of the apex address

### IP

- Geo, ISP, organisation, ASN and hosting/proxy flags
- RIR allocation via RDAP
- Reverse DNS
- Shodan InternetDB: known ports, hostnames, CPEs, CVEs
- Port scan with service banners

### Email

- MX records
- Deliverability posture
- Gravatar presence via SHA-256 hash
- GitHub, Keybase, Twitter, Reddit account checks
- Domain A record and scan

### Person

- Handle checks across GitHub, Keybase, Instagram and TikTok
- GitHub and Keybase profile fields
- Opened browser tabs: Google, Google Images, news, Bing, DuckDuckGo, social dorks, file and fact dorks, X, Instagram, Facebook, TikTok, LinkedIn, Reddit, YouTube, Namechk, WhatsMyName, Wayback, Yandex Images, Wikipedia, IMDb, Wikidata, Epieos, HIBP

## Scanner

35 common ports by default, 1-1024 with `-deep`. Threaded, so a full pass takes a few seconds.

On an open port it also grabs the HTTP banner, page title, `Server` and `X-Powered-By` leaks, TLS version and certificate subject/issuer/expiry (sent with SNI), and flags missing HSTS, CSP and X-Frame-Options.

Services marked as attack surface get a hint line:

```
  - open 2375/docker  <= attack surface
  - open 6379/redis   <= attack surface

  hints
    · Docker API unauth — RCE: docker -H tcp://1.2.3.4:2375 ps
    · Redis — redis-cli -h 1.2.3.4 ping
```

## Options

| Flag | Effect |
| --- | --- |
| `-deep` | Ports 1-1024, more subdomains |
| `-nmap` | Use nmap instead of TCP connect |
| `-json` | Dump raw JSON to `./bh-out/` |
| `-nobrowser` | Do not open browser tabs |
| `-p NAME` | Person mode |
| `-batch FILE` | One target per line, `#` comments |
| `-noanim` | Skip the banner animation |
| `-h` | Help |

## Batch

`targets.txt`:

```
# a comment
example.com
8.8.8.8
someone@example.com
```

```bash
./blackhole.py -batch targets.txt
```

Each error is caught, so one bad target does not stop the run.

## Example

```
══ Port scan 93.184.216.34
  + open 80/http
    → http:80        HTTP 200 · Example Domain
    server           ECS (dcb/7F83)
  + open 443/https
    tls              TLSv1.3
    cert-subject     CN = example.com
    cert-notafter    Feb 22 08:36:00 2027 GMT

  hints
```

## Limits

Honest list:

- Keyless sources only. No history, no banner archive, no breach data.
- X, Instagram and Reddit block plain scraping, so the person mode opens tabs where you are logged in instead of parsing.
- Cloudflare-fronted domains hide the origin; everything you get is the edge.
- CVE results come from Shodan InternetDB, which lags and is incomplete.
- Geo is IP-based and wrong for mobile and VPN traffic.
- On Windows the tool forces UTF-8 output and falls back to ASCII glyphs.
- `-deep` on a big domain can take a while.

## Adding keys

The natural next step is Shodan, Censys, VirusTotal and HIBP. None are wired yet. Each is one request and one response formatter.

## Legal

Passive only. Nothing is written to the target. Port scanning is TCP connect, so it is noisy but safe. Sites with WAF rate limits may block you partway; that is normal.

## License

MIT. Do what you want, keep the notice.
