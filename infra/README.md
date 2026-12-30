# Run the app on a home server

This guide puts the app on an Ubuntu server at home and gives it a free public HTTPS address,
`https://<machine>.<tailnet>.ts.net`, using Tailscale Funnel. You need no domain and open no router
ports. The project first planned to use AWS EC2; a server that is already running costs nothing extra.

```
browser ──HTTPS──▶ Tailscale's relay ──encrypted──▶ your server
                                                     tailscaled, port 443   (removes the HTTPS)
                                                       └─▶ 127.0.0.1:18430   app (Docker)
                                                             └─▶ db (Docker, no open port)
```

The server makes an outgoing connection to Tailscale, and visitors arrive through that connection.
That is why the router needs no open ports.

| File | What it does |
|---|---|
| `backend/Dockerfile` | Builds one image with the API and the built website |
| `.github/workflows/deploy.yml` | Builds that image after CI passes on `main` and stores it on GitHub |
| `infra/docker-compose.prod.yml` | Describes the containers: `db`, `app` and the one-off `importer` |
| `infra/update.sh` | Downloads a version and starts it. You run it on the server |
| `infra/smoke-test.sh` | Tests the containers on a laptop, without Tailscale |

**Four Docker terms:** an *image* is a packaged program with everything it needs. A *container* is
a running copy of an image. A *volume* is storage that outlives containers; the database is in one.
*Compose* starts several containers together from one file.

## Before you start: what "public" means

- **Anyone on the internet can open the app**, without Tailscale or a password. Bots will visit too.
- **The machine and tailnet names become public.** They are in the address, and every HTTPS
  certificate is listed in public [certificate transparency logs](https://tailscale.com/kb/1153/enabling-https)
  that can't be erased. If the machine already uses `tailscale serve` with HTTPS, its name is already
  there. You can rename a machine in the Tailscale admin console before step 5, but that also changes
  the address of anything it already serves.
- **The site is down whenever the server, its internet connection or Tailscale is.** Funnel is a beta
  feature with bandwidth limits that Tailscale doesn't publish. That is fine for a portfolio.
- **The Ask box spends money** on your Anthropic account. The app allows 10 questions a minute per
  address and 500 a day in total. It keeps those counts in memory, so a restart resets them. Your real
  protection is a monthly **spend limit**: set one in the
  [Claude Console](https://platform.claude.com/spending/spend-limits) before step 5. Once it is
  reached, the Ask box says it is unavailable and the rest of the app keeps working.
- **What limits the damage if the app has a security hole:** it runs as an ordinary user without
  Linux's special powers, has a memory limit, and its port and the database aren't reachable from
  your network. It isn't perfect isolation: a container can still make connections to other devices
  on your home network. Keep the server and the app updated.

## 1. Check the server

These commands only read information. Run them on the server:

```bash
uname -m                   # processor type
free -h                    # memory: look at "available"
df -h /                    # disk: look at "Avail"
docker version             # is Docker installed? look at the Server version
docker compose version
docker ps                  # which containers already run here?
sudo ss -ltnp              # which ports are in use, and by which program?
tailscale version
tailscale serve status     # what does Tailscale already share?
```

| Check | What you need |
|---|---|
| Processor | `x86_64`. `aarch64` or `arm64` means an ARM processor, which runs different machine code: our image would stop with `exec format error`. The PostGIS image is also published only for x86, so on ARM stop here and use another machine |
| Memory | About 2 GB available. The app normally uses about 250 MB and the database about 100 MB. The limits in the compose file stop them at 2 GB and 1 GB |
| Disk | About 5 GB available |
| Docker | Version 28 or newer, with Compose. Older versions let other devices on your network reach ports that were [meant for the server only](https://docs.docker.com/engine/network/port-publishing/) |
| App port | Nothing on 18430. `sudo ss -ltnp \| grep ':18430 '` should print nothing. If it is taken, choose another free number below 32768 and use it as `APP_PORT` in step 3 and everywhere this guide says 18430 |
| Tailscale | Version 1.52 or newer, when today's `funnel` commands arrived |
| Port 443 in Tailscale | No entry in `tailscale serve status` without a port number after `.ts.net`. If there is one, stop: it uses the port Funnel needs |

If another program already listens on the server's own port 443, Funnel still works, but devices on
your tailnet that open this machine's port 443 will get this app instead of that program.

## 2. Install Docker, only if it is missing

Skip this if step 1 showed a new enough version. Otherwise follow
[Docker's Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/) (the `apt` repository
method).

- **If the server already runs containers**, installing, upgrading or restarting Docker stops them
  for a moment. Choose a good time, and check with `docker ps` that they come back.
- **Don't create or change `/etc/docker/daemon.json`.** It applies to every container on the server.
  This app needs nothing there; its log limit is in its own compose file.

If `docker ps` says `permission denied`, let your user run Docker, then log out and back in. This
gives that user the same power as `sudo`, without asking for a password:

```bash
sudo usermod -aG docker "$USER"
```

## 3. Get the code and create `.env`

```bash
git clone https://github.com/ajruplinger/Accessible-Sidewalk-Map.git ~/sidewalk-map
cd ~/sidewalk-map
cp .env.example .env
chmod 600 .env        # only your user can read it
sed -i "s/^DB_PASSWORD=$/DB_PASSWORD=$(openssl rand -hex 32)/" .env    # a random password
nano .env
```

In `nano`, fill in the rest, then save with Ctrl+O, Enter and leave with Ctrl+X:

| Setting | Value |
|---|---|
| `DB_PASSWORD` | Already filled in. It takes effect only when the database is first created, so don't change it later |
| `LLM_API_KEY` | Your Anthropic API key. Type or paste it only here, never into a chat, an issue or the repo. Empty turns the Ask box off |
| `LLM_MODEL` | Leave empty for the app's default model |
| `APP_PORT` | Leave empty for 18430 |

The full Compose command is long, so give it a short name. Every later step uses it:

```bash
echo "alias sidewalk='docker compose --env-file ~/sidewalk-map/.env -f ~/sidewalk-map/infra/docker-compose.prod.yml'" >> ~/.bashrc
source ~/.bashrc
```

(The `docker-compose.yml` in the repo root is the development database. Don't use it here.)

## 4. Start the app and load the map

The image must exist first: on GitHub's **Actions** tab, the newest **Publish image** run should be
green. Then:

```bash
bash infra/update.sh
```

It should end with `Running version ...`. If the download says `denied` or `unauthorized`, the image
is still private, as new ones are. On your GitHub profile open **Packages → accessible-sidewalk-map →
Package settings**, make it public and try again. It contains only code from this public repo, no
secrets. GitHub doesn't let you make it private again.

The database is empty at this point. Load the map, then restart the app, because it reads the walking
network into memory only when it starts:

```bash
sidewalk run --rm importer
sidewalk restart app
sidewalk logs --tail 20 app
```

The importer downloads fresh OpenStreetMap data, which takes a minute or two. It should print about
17,600 nodes, 29,700 edges and 730 places. If it says the download failed, OpenStreetMap's server is
busy: wait a few minutes and run it again. A failed import keeps the old data.

## 5. Check it privately, then make it public

**On the server:**

```bash
curl http://127.0.0.1:18430/health                      # {"status":"UP"}
curl "http://127.0.0.1:18430/api/places?q=capitol"      # a list of places, not []
docker port sidewalk-map-app-1                          # must say 127.0.0.1, not 0.0.0.0
```

**In your laptop's browser**, still privately. This makes port 18430 on the laptop lead to the
server through SSH. While it runs, open <http://localhost:18430> and plan a route:

```bash
ssh -L 18430:127.0.0.1:18430 <you>@<server>
```

**Save what Tailscale shares now**, so you can prove nothing else changed:

```bash
tailscale serve status | tee ~/serve-before.txt
```

**Turn Funnel on for port 443 only:**

```bash
sudo tailscale funnel --bg --https=443 18430
```

`--bg` keeps it on in the background, also after a reboot. `--https=443` is the public port and
18430 is the app's. The first time, Tailscale may print a link where you approve Funnel for your
tailnet.

> **Funnel is set per public port.** Everything on a port that has Funnel is public, and everything on
> other ports stays private. Funnel can also use 8443 and 10000, so never run it with a port that a
> private `tailscale serve` entry uses. Also don't run `tailscale serve` on 443 later: the last
> command wins, and the site would become private.

**Check what is exposed:**

```bash
tailscale serve status | tee ~/serve-after.txt
diff ~/serve-before.txt ~/serve-after.txt
```

The new address must say `(Funnel on)`. Every entry you had before must still be there and say
`(tailnet only)`. If one of those says `(Funnel on)`, turn Funnel off for that port straight away.

**Test it as a stranger:** open the address on a phone with Wi-Fi and Tailscale off. A new address can
take up to 10 minutes to work.

**Test the rate limit** from a laptop with Tailscale off. Each request claims a different fake address,
and the question is blank, so it costs nothing:

```bash
for i in $(seq 12); do
  curl -s -o /dev/null -w '%{http_code}\n' -H "X-Forwarded-For: 192.0.2.$i" \
    -H 'Content-Type: application/json' -d '{"text":""}' https://<machine>.<tailnet>.ts.net/api/ask
done
```

You should see `200` about ten times and then `429`: the fake addresses didn't help. While the laptop
is blocked, the Ask box should still work on the phone, because each visitor has their own limit.

**Turn it off** at any time. This removes only the entry on port 443:

```bash
sudo tailscale funnel --https=443 off
tailscale serve status        # your other entries should still be listed
```

> **Never run `tailscale funnel reset` or `tailscale serve reset`** if you share anything else. Either
> one deletes every entry, including the private ones.

## 6. Look after it

**Update** after merging to `main`, once the **Publish image** run is green:

```bash
cd ~/sidewalk-map
bash infra/update.sh
```

The script downloads the new version, starts it, waits until it is healthy and removes the version it
replaced. The site is down for a few seconds. If a change says the map must be imported again, repeat
the `importer` and `restart` commands from step 4; do that too whenever you want newer map data.

**Go back to an older version** with its commit hash: `bash infra/update.sh <commit>`. This doesn't
undo database changes. If the newer version added a migration, the older one won't start.

**Everyday commands:**

```bash
sidewalk ps                      # both should say "healthy"
sidewalk logs --tail 100 app     # add -f to follow along, Ctrl+C to stop
sidewalk up -d                   # after editing .env
sidewalk down                    # stop the app; the data stays
sidewalk pull db && sidewalk up -d    # get fixes for the database image, a few times a year
```

Three warnings, because other things may run on this server:

- `sidewalk down --volumes` deletes the database.
- `docker system prune` and `docker image prune --all` can delete other programs' files. Nothing here
  needs them.
- Turn Funnel off before a long stop, or visitors see an error page.

**Backups** aren't needed. The app stores nothing about visitors, the map comes from OpenStreetMap and
the code from GitHub. To move to a new server, repeat this guide.

**After a reboot** Docker starts the containers and Tailscale turns Funnel back on. Check once with
`sidewalk ps` and `tailscale serve status`.

## If something goes wrong

| Symptom | Likely cause and fix |
|---|---|
| `Couldn't download that version` | The image isn't published yet (look at **Actions**) or is still private (step 4) |
| `Your local changes ... would be overwritten` | A tracked file was edited on the server. `git status` shows which |
| `port is already allocated` or `address already in use` | Another program has the port. Choose another `APP_PORT`, run `sidewalk up -d`, then run the Funnel command again with the new number |
| `exec format error` | The server is ARM (step 1) |
| `app` keeps restarting | Read `sidewalk logs app`. `password authentication failed` means `DB_PASSWORD` changed after the database was created |
| The site loads but routes say the network isn't loaded | The map wasn't imported, or the app wasn't restarted afterwards (step 4) |
| Works on the server, not from outside | Check that `tailscale serve status` says `(Funnel on)`, and allow 10 minutes for a new address |
| The public address shows `502` | Tailscale can't reach the app. Check `sidewalk ps` and that the port matches |
| The Ask box is unavailable | `LLM_API_KEY` is empty or wrong, or the spend limit is reached. Read `sidewalk logs app` |

## Test the containers on your laptop

With Docker running and port 18431 free, run this from the repo root (Git Bash on Windows). It should
end with `All smoke tests passed.` and removes only what it created:

```bash
bash infra/smoke-test.sh
```
