# Deployment setup

Do these steps once. After that, every merge to `main` deploys itself: CI passes, then
`.github/workflows/deploy.yml` builds the image, pushes it to GitHub's container registry (GHCR)
and updates the server over SSH. Until step 6 is done, the Deploy workflow skips itself.

```
browser ──443──▶ caddy ──8000──▶ app ──5432──▶ db (PostGIS)
                 only caddy has ports open to the internet
```

| File | What it does |
|---|---|
| `backend/Dockerfile` | Builds one image with the API and the built frontend |
| `infra/docker-compose.prod.yml` | Runs `db`, `app` and `caddy`, plus the one-off `importer` |
| `infra/Caddyfile` | HTTPS and forwarding to the app |
| `infra/smoke-test.sh` | Tests the whole stack on your own machine |

## Try it locally first

With Docker running and ports 80 and 443 free, run this from the repo root (Git Bash on Windows):

```bash
bash infra/smoke-test.sh
```

It should end with `All smoke tests passed.` It deletes its containers and volumes when it finishes.

## 1. AWS account and billing alert

1. Create the AWS account and turn on MFA for the root user.
2. In **Billing and Cost Management → Budgets**, create a monthly cost budget with email alerts
   **before creating anything else**. A budget only warns you; it doesn't stop spending.

## 2. EC2 instance

- **Image:** the current Ubuntu Server LTS, **64-bit (x86)**. Our images are built for x86, so an
  Arm instance (such as `t4g`) won't run them.
- **Size:** `t3.small` (2 GB of memory) is a sensible start. PostGIS, the app and Caddy share it.
- **Disk:** 20 GB.
- **Key pair:** create one and keep the private key safe. This one is for you, not for GitHub.
- **Elastic IP:** allocate one and associate it, so the address survives a stop and start.

Security group, inbound rules:

| Port | Source | Why |
|---|---|---|
| 80 | Anywhere | Certificate checks and the redirect to HTTPS |
| 443 | Anywhere | The site |
| 22 | Anywhere | SSH. GitHub's runners have no fixed address, so access relies on keys |

Don't open 5432 or 8000. SSH in and check that password login is off:

```bash
sudo sshd -T | grep -i passwordauthentication    # must print: passwordauthentication no
```

If it says `yes`, set `PasswordAuthentication no` in a file under `/etc/ssh/sshd_config.d/`, run
`sudo systemctl restart ssh`, and check again.

## 3. Docker

Install Docker Engine and the Compose plugin from
[Docker's Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/) (the `apt`
repository method). Then:

```bash
sudo usermod -aG docker $USER      # use docker without sudo; log out and back in afterwards
# Cap log size so logs can't fill the disk.
echo '{"log-driver": "local"}' | sudo tee /etc/docker/daemon.json
sudo systemctl restart docker
```

## 4. Code and `.env`

The workflow expects the repo at `~/app`:

```bash
git clone https://github.com/ajruplinger/Accessible-Sidewalk-Map.git ~/app
cd ~/app
openssl rand -hex 32               # copy the output into DB_PASSWORD below
nano .env
chmod 600 .env                     # only your user can read it
```

`.env` needs:

```
DB_PASSWORD=<the hex string>
DOMAIN=sidewalks.example.com
LLM_API_KEY=
```

- Use the hex password. It goes inside a database URL, where characters like `@` or `/` would break.
- `DB_PASSWORD` only takes effect when the database is first created. Changing it here later
  doesn't change the password inside Postgres.
- `DOMAIN` has no `https://`. `LLM_API_KEY` can stay empty until the Ask box is ready.

## 5. DNS

At your domain provider, add an `A` record from the domain to the Elastic IP. Wait until
`nslookup sidewalks.example.com` shows that address. Caddy can't get a certificate before then.

## 6. GitHub secrets

Make a separate key for GitHub, so you can revoke it without losing your own access. On your
laptop:

```bash
ssh-keygen -t ed25519 -f sidewalk_deploy -N "" -C github-deploy
```

Add the contents of `sidewalk_deploy.pub` as a new line in `~/.ssh/authorized_keys` on the server.
Then, under **Settings → Secrets and variables → Actions** in the repo, add:

| Secret | Value |
|---|---|
| `EC2_HOST` | The Elastic IP |
| `EC2_USER` | `ubuntu` |
| `EC2_SSH_KEY` | Everything in the private `sidewalk_deploy` file, including the BEGIN and END lines |
| `DOMAIN` | The same domain as in `.env` |

Delete both key files from your laptop once the deploy works. Never put them in the repo.

## 7. First deploy

1. In the **Actions** tab, open the newest **Deploy** run and choose **Re-run all jobs**, or merge
   something to `main`.
2. The first run will probably fail at "Update the server" with a `denied` or `unauthorized` pull
   error, because new GHCR packages start private. On your GitHub profile open **Packages →
   accessible-sidewalk-map → Package settings** and change the visibility to public. The image
   contains only code from this public repo, no secrets. GitHub doesn't let you make a public
   package private again.
3. Re-run the failed job. `https://<your domain>/health` should show `{"status":"UP"}`.

## 8. Load the map data

On the server (this needs the data pipeline, workstream W1-P, to be merged and deployed):

```bash
cd ~/app
docker compose --env-file .env -f infra/docker-compose.prod.yml run --rm importer
docker compose --env-file .env -f infra/docker-compose.prod.yml restart app
```

The restart is needed because the app reads the walking network into memory only when it starts.
Do both again whenever you want newer OpenStreetMap data.

## Everyday commands

Run these from `~/app`. Always include `-f`: the `docker-compose.yml` in the repo root is the
development database.

```bash
docker compose --env-file .env -f infra/docker-compose.prod.yml ps
docker compose --env-file .env -f infra/docker-compose.prod.yml logs --tail 100 app
docker compose --env-file .env -f infra/docker-compose.prod.yml up -d    # after editing .env
```

Never add `--volumes` to `down` here. It deletes the database and the HTTPS certificates.

**Undoing a bad deploy:** revert the commit on GitHub and let the workflow deploy the revert. If it
can't wait, start an older image by its full commit hash. Migrations aren't undone, so this is only
safe if the bad commit didn't change the database:

```bash
IMAGE_TAG=<commit hash> docker compose --env-file .env -f infra/docker-compose.prod.yml up -d app
```

## If something goes wrong

| Symptom | Likely cause |
|---|---|
| Deploy run is green but nothing deployed | Open the run; the notice names the missing secret, or says `main` has moved on |
| `Permission denied (publickey)` | The public key isn't in `authorized_keys`, or `EC2_SSH_KEY` is incomplete |
| `exec format error` | The instance is Arm; use an x86 type |
| `app` keeps restarting | A failed migration or a wrong database password; read `logs app` |
| Browser certificate error | DNS doesn't point at the instance yet, or port 80 is closed; read `logs caddy` |
