# IDMS command runbook

Open this file in Neovim from the project directory.

```bash
nvim docs/nvim-runbook.md
```

## Run the existing installation on my Fedora machine

### Start after reboot

```bash
cd ~/Projects/idms
sudo systemctl start docker
docker compose up -d app
docker compose ps
curl -fsS -o /dev/null -w 'IDMS HTTP %{http_code}\n' http://127.0.0.1:8000/
```

Expect HTTP `200`. Open [IDMS](http://127.0.0.1:8000/). Compose starts the app and PostgreSQL. My existing `.env` uses host database port `5434`. Keep that file and its existing database password.

For document indexing, search, or Q&A, check Ollama. If the check fails, run `ollama serve` in a separate terminal and leave it running. If Ollama was installed as a system service, use `sudo systemctl start ollama` instead.

```bash
curl -fsS http://127.0.0.1:11434/api/tags
ollama list
```

### Stop or rebuild

```bash
cd ~/Projects/idms
docker compose stop
```

This keeps the PostgreSQL volume and uploaded PDFs. After changing code, rebuild and start the app with:

```bash
docker compose up -d --build app
docker compose ps
```

### Check a startup problem

```bash
docker compose ps -a
docker compose logs --tail=80 app db
docker compose exec -T db pg_isready -h 127.0.0.1 -U idms -d idms
```

If the app reports a refused PostgreSQL connection, check that `db` is running and the host port in `.env` matches the mapping in `docker compose ps`. Inside the database container, PostgreSQL listens on `5432`.

## Install on another machine

For Windows, follow the [Ubuntu on WSL 2 guide](windows-install.md). Agents can use the [Windows installation checklist](windows-agent-install.md).

The commands below use Docker Engine on Fedora or another Linux distribution. Docker supplies PostgreSQL, FastAPI, and the frontend. Install Git, Docker with the Compose plugin, and Ollama on the host. Neovim is used in the examples to edit `.env`. For another Linux distribution, use its Docker Engine installation guide. Docker Desktop requires host networking enabled and Linux containers for this Compose configuration. [Docker Engine installation](https://docs.docker.com/engine/install/) · [Docker Desktop host networking](https://docs.docker.com/engine/network/drivers/host/#docker-desktop)

### 1. Install prerequisites on a fresh Fedora system

If Docker Engine and Compose are already installed, skip the Docker repository and package installation commands.

```bash
sudo dnf install git neovim curl
sudo dnf config-manager addrepo --from-repofile https://download.docker.com/linux/fedora/docker-ce.repo
sudo dnf install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
docker compose version
```

Run `docker ps` to confirm your user can access the daemon. If access is denied, follow Docker’s Linux post-install instructions for user access, then sign out and back in. [Fedora installation](https://docs.docker.com/engine/install/fedora/) · [Docker user access](https://docs.docker.com/engine/install/linux-postinstall/)

Install Ollama if it is missing. [Official Ollama installation for Linux](https://docs.ollama.com/linux)

```bash
curl -fsSL https://ollama.com/install.sh | sh
```

Check the server with `curl -fsS http://127.0.0.1:11434/api/tags`. If it is stopped, start the Ollama service or run `ollama serve` in another terminal. Then download the models once.

```bash
ollama pull embeddinggemma:latest
ollama pull qwen3:4b-instruct
ollama list
```

### 2. Clone and configure IDMS

Use an account with access to the repository if GitHub prompts for authentication.

```bash
mkdir -p ~/Projects
cd ~/Projects
git clone https://github.com/ilyas-bkgo/IDMS.git idms
cd idms
mkdir -p data
umask 077
test -f .env || cp .env.example .env
nvim .env
```

Set `IDMS_DB_PASSWORD` to a new, strong password for this fresh database. Keep it in the ignored `.env` file. Leave `IDMS_DB_PORT=5432` if that port is free, or enter another free port such as `5434`. If `id -u` or `id -g` shows a value other than `1000`, set `IDMS_UID` and `IDMS_GID` in `.env` to the respective values so the app can write PDFs.

### 3. Build, start, and create the first admin

```bash
docker compose up -d --build app
docker compose ps
curl -fsS -o /dev/null -w 'IDMS HTTP %{http_code}\n' http://127.0.0.1:8000/
```

Compose waits for PostgreSQL and the app runs its migrations. If the first HTTP check runs before the app is ready, repeat it or check `docker compose logs --tail=50 app`. Once the site responds, create the first admin. Replace the example email with the one you will use, then choose the admin password at the prompts.

```bash
docker compose exec app python backend/manage.py create-admin \
  --email admin@example.com --name "Local Admin"
```

Open [IDMS](http://127.0.0.1:8000/) and sign in. Upload a fictional PDF and wait for it to become ready to check that indexing works. To move an existing library, transfer and restore its database dump and PDF archive. [Backup and restore guide](pfe/sauvegarde-restauration.md)

## Run FastAPI directly with Uvicorn for development

Use this path when you want to run the app from your working files. Docker still runs PostgreSQL. Install Python 3.11 or newer, then create the virtual environment once. For host-side PDF previews and OCR on Fedora, install Poppler and Tesseract with the language data you use.

```bash
cd ~/Projects/idms
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
sudo dnf install poppler-utils tesseract tesseract-langpack-eng tesseract-langpack-fra tesseract-langpack-ara
```

Stop the containerized app to free port `8000`, keep PostgreSQL running, and start local Uvicorn.

```bash
docker compose stop app
docker compose up -d --wait db
backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
backend/.venv/bin/python -m uvicorn --app-dir backend main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Press **Ctrl+C** in the Uvicorn terminal to stop the local app. Run `docker compose up -d --build app` to switch back to the Docker app.
