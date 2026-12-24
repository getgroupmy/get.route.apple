# GET.route Apple Maps on the Mac Mini M4 Pro (applemap2.getcdn.link)

The **second** Apple Maps server (`applemap2.getcdn.link`) runs on the
office's **Mac Mini M4 Pro**. It moved there from the NAS in December 2026,
with GET.route's `waze2` and the Google Maps `gmap2`, and was set up by hand
rather than from this repository's guides, so this page records how it runs.
The first server (`applemap.getcdn.link`) is on the **Mac Mini M6**
([`../mac/README.md`](../mac/README.md)).

```
                 ┌─► applemap.getcdn.link   ─ M6's tunnel     ─► Apple Maps on the Mac Mini M6      http://127.0.0.1:8400   first
 GET.ride ───────┤
 other apps      └─► applemap2.getcdn.link  ─ M4 Pro's tunnel ─► Apple Maps on the Mac Mini M4 Pro  http://127.0.0.1:8085   second
```

## What runs, and where

| | |
|---|---|
| Job | `my.getride.applemap2`, a system launch job (`/Library/LaunchDaemons`) running as the user `kabeer`, so it starts at boot without anyone logging in |
| Runs | `uvicorn app.main:app --host 127.0.0.1 --port 8085` |
| Folder | `~/srv/get-route-apple` (Python in `~/srv/get-route-apple/venv`) |
| Listens on | `127.0.0.1:8085`, this Mac only |
| Address | `applemap2.getcdn.link`, through the M4 Pro's Cloudflare Tunnel (`cloudflared`, a system service with its token in `/Library/Application Support/com.cloudflare.cloudflared/token`), which also carries `waze2` and `gmap2` |

The Mac also has a GitHub Actions runner registered for this repository
(`actions.runner.getgroupmy-get.route.apple.mac-mini-m4pro`). This
repository's workflow (`.github/workflows/ci.yml`) runs the tests; nothing
updates the server from GitHub on its own.

The M4 Pro's other ports, so a new service doesn't take one:

| Port | Service |
|---|---|
| 8085 | **Apple Maps (this)**, `applemap2.getcdn.link` |
| 8088 | GET.route Waze console, `waze2.getcdn.link` |
| 8089 | Google Maps console, `gmap2.getcdn.link` |
| 8100, 8101–8108 | GET.route Waze pool and its workers |
| 8110 | Google Maps scraper |

## Check it

```bash
curl -s https://applemap2.getcdn.link/health; echo
```

It answers `"service":"get.route.apple"`, `"status":"ok"` and the version. On the Mac:

```bash
sudo launchctl list | grep my.getride.applemap2; curl -s http://127.0.0.1:8085/health; echo
```

## Update it

**From the console:** `applemap2.getcdn.link/admin` › **Changelog** › **Check
for updates** › **Update and restart**. Update the M6 and the M4 Pro one at
a time: apps use the other while one restarts. This works only if
`~/srv/get-route-apple` is a git checkout of `main`.

**From the terminal:**

```bash
cd ~/srv/get-route-apple && git pull && venv/bin/pip install -q -r requirements.txt && sudo launchctl kickstart -k system/my.getride.applemap2
```

## Settings

Its console's **Settings** keeps Apple's calls a day at **4,500** (the M6
20,000), so the two stay under Apple's 25,000 a day with the same key.

## Back it up

Time Machine (or the NAS's Time Machine share) covering `~/srv` keeps its
database, `.env` and Apple key (`secrets/`). Without them the console's apps,
keys and users are lost.
