# Install IDMS on Windows

Use **Ubuntu on WSL 2**. Run Docker Engine, Docker Compose, and Ollama inside the same Ubuntu distribution. Open IDMS from your Windows browser. The Compose configuration uses Linux host networking so FastAPI can reach PostgreSQL and Ollama inside Ubuntu. [Docker host networking](https://docs.docker.com/engine/network/drivers/host/) · [WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking#accessing-linux-networking-apps-from-windows-localhost)

## 1. Set up Ubuntu

Open **PowerShell as Administrator** and run:

```powershell
wsl --install -d Ubuntu
```

Restart Windows if prompted. Open Ubuntu from the Start menu and create a Linux username and password. In PowerShell, confirm that Ubuntu is listed with version `2`:

```powershell
wsl --list --verbose
```

If Ubuntu is already installed with version `1`, use `wsl --set-version Ubuntu 2`. Use the distribution name shown by `wsl --list --verbose` if it differs. [Microsoft WSL installation guide](https://learn.microsoft.com/en-us/windows/wsl/install)

## 2. Install Docker and Ollama inside Ubuntu

Run the rest of the setup in the **Ubuntu terminal**. Install Git and the tools used below:

```bash
sudo apt update
sudo apt install git curl nano
```

Follow Docker’s Ubuntu instructions to install **Docker Engine and the Docker Compose plugin** inside Ubuntu. Follow Docker’s Linux post-install steps if your user cannot run Docker commands. If `systemctl` reports that systemd is unavailable, enable it in Ubuntu and restart WSL as described in Microsoft’s guide. [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Docker user access](https://docs.docker.com/engine/install/linux-postinstall/) · [systemd in WSL](https://learn.microsoft.com/en-us/windows/wsl/systemd)

```bash
sudo systemctl start docker
docker compose version
docker info --format '{{.OSType}}'
```

The last command should print `linux`. Run `docker context ls` if you already use Docker Desktop and need to check which engine the Ubuntu CLI is targeting. This guide uses the engine running in Ubuntu.

Install Ollama **inside Ubuntu** using the [official Linux instructions](https://docs.ollama.com/linux). Start it with `sudo systemctl start ollama` if installed as a service, or run `ollama serve` in a separate Ubuntu terminal. Once its local API responds, pull both models:

```bash
curl -fsS http://127.0.0.1:11434/api/tags
ollama pull embeddinggemma:latest
ollama pull qwen3:4b-instruct
ollama list
```

## 3. Clone and configure IDMS

Clone into Ubuntu’s home directory, for example `~/Projects/idms`.

```bash
mkdir -p ~/Projects
cd ~/Projects
git clone https://github.com/ilyas-bkgo/IDMS.git idms
cd idms
mkdir -p data
umask 077
test -f .env || cp .env.example .env
nano .env
```

Set `IDMS_DB_PASSWORD` to a strong password for a new database. Keep the password already used by an existing database volume. Leave `IDMS_DB_PORT=5432` if the port is free inside Ubuntu, or choose an available port such as `5434`. If either `id -u` or `id -g` differs from `1000`, set `IDMS_UID` and `IDMS_GID` in `.env` to the values printed by those commands so the app user can write to `data/`.

## 4. Start IDMS and create the first admin

```bash
docker compose up -d --build app
docker compose ps
curl -fsS -o /dev/null -w 'IDMS HTTP %{http_code}\n' http://127.0.0.1:8000/
```

Compose waits for PostgreSQL, then the app runs its migrations. If the HTTP check runs before the server is ready, retry it after a few seconds. Once it returns `200`, create the first admin **on a fresh database**. Replace the example email and enter the admin password at the prompts.

```bash
docker compose exec app python backend/manage.py create-admin \
  --email admin@example.com --name "Local Admin"
```

Open [IDMS in your Windows browser](http://127.0.0.1:8000/) and sign in. To check the full setup, upload a fictional PDF, wait for it to become ready, and open a search result or citation. A fresh installation starts with an empty library. To move your existing library, restore both the database dump and the PDF archive. [Backup and restore guide](pfe/sauvegarde-restauration.md)

## Daily use and troubleshooting

Run `docker compose stop` from the project directory to stop both containers and keep the database and PDFs. After a Windows reboot, open Ubuntu, start Docker if needed, and run `docker compose up -d app`. Start Ollama for indexing, search, and Q&A. Rebuild with `docker compose up -d --build app` after updating the source.

| Symptom | What to check |
| --- | --- |
| Docker daemon unavailable or permission denied | Start Docker in Ubuntu and confirm your user has Docker access. |
| App exits with a PostgreSQL connection error | Run `docker compose ps -a` and `docker compose logs --tail=60 app db`. Check that `db` is healthy and `IDMS_DB_PORT` matches the published port. |
| Ubuntu returns HTTP 200 but the Windows browser cannot connect | Check that you are opening `http://127.0.0.1:8000/` on the same Windows machine and review [WSL localhost access](https://learn.microsoft.com/en-us/windows/wsl/networking#accessing-linux-networking-apps-from-windows-localhost). |
| Sign-in works but indexing or Q&A fails | In Ubuntu, check `curl -fsS http://127.0.0.1:11434/api/tags` and confirm both models appear in `ollama list`. |

The Compose workflow was tested on Linux. This Windows guide documents the WSL 2 installation path.

[Repository README](../README.md) · [Installation checklist for agents](windows-agent-install.md)
