# Agent checklist for installing IDMS on Windows

Use this procedure when the user asks you to install IDMS on a Windows machine. The expected result is a running app accessible from a Windows browser, with healthy PostgreSQL and local Ollama ready for indexing and Q&A. The user creates or signs in with the admin account through the interactive prompts.

## 1. Identify the environment

- Confirm that your shell or desktop tools actually target the user's Windows machine. Check `wsl --list --verbose` from Windows and identify an Ubuntu distribution running WSL 2.
- If Ubuntu is missing, use the [Windows setup guide](windows-install.md#1-set-up-ubuntu). Installation may require an administrator prompt, a restart, or the user choosing a Linux username and password. Report exactly which step needs their input and resume after it completes.
- Run Linux commands inside that same Ubuntu distribution. From PowerShell, you can use `wsl -d Ubuntu -- bash -lc 'COMMAND'`. Substitute the distribution name shown by WSL. Keep the checkout and data under the Ubuntu home directory.

## 2. Prepare dependencies in Ubuntu

1. Check for Git, a working local Docker Engine, the Compose plugin, and Ollama. Use `git --version`, `docker info --format '{{.OSType}}'`, `docker compose version`, and `ollama --version`.
2. If Docker is missing, follow the [official Ubuntu installation steps](https://docs.docker.com/engine/install/ubuntu/) for Docker Engine and Compose. Start the engine inside Ubuntu. If the CLI points at Docker Desktop or a remote host, identify the local Ubuntu engine before running Compose. Follow the [Windows guide](windows-install.md#2-install-docker-and-ollama-inside-ubuntu) for systemd, user access, and Ollama installation.
3. Verify Ollama in Ubuntu with `curl -fsS http://127.0.0.1:11434/api/tags`. Start the local service if needed. Check `ollama list` and pull missing models with `ollama pull embeddinggemma:latest` and `ollama pull qwen3:4b-instruct`.

## 3. Configure and start IDMS

1. Use the existing IDMS checkout if present. Otherwise clone `https://github.com/ilyas-bkgo/IDMS.git` under `~/Projects/idms`. Create the `data/` directory in the checkout.
2. Keep an existing `.env` and its database password. For a fresh database, copy `.env.example` to `.env` with restricted permissions, generate a strong password, and write it directly to `.env` without displaying it. Check for port conflicts in Ubuntu before choosing the database port. Match `IDMS_UID` and `IDMS_GID` to the data directory owner if needed.
3. From the project root, run `docker compose up -d --build app`. Wait for `db` to become healthy and the app to respond. Use `docker compose logs --tail=60 app db` for errors. Preserve existing volumes and PDF files when troubleshooting.
4. On a fresh database, run `docker compose exec app python backend/manage.py create-admin --email admin@example.com --name "Local Admin"` with the user's chosen email. Let the user enter their password at the terminal prompts or give them the exact command to run there. Keep passwords out of chat and command arguments. If an admin already exists, let the user sign in with it.

## 4. Verify and report

- Check `docker compose ps` for a healthy `db` and a running `app`.
- Verify HTTP 200 at `http://127.0.0.1:8000/` **from Ubuntu** and **from Windows**. For the Windows check, open the browser or run `curl.exe -f http://127.0.0.1:8000/` from PowerShell. If you can only reach Ubuntu, report that the Windows-side check is pending.
- Confirm both model names in `ollama list`. For an end-to-end installation check, use a fictional PDF in a signed-in session and verify indexing and a citation. Report model availability separately from an end-to-end test.
- Report what passed, anything awaiting user input, the app URL, and the everyday start and stop commands. If moving an existing library, use the [backup and restore procedure](pfe/sauvegarde-restauration.md).

[Windows installation guide](windows-install.md) · [Compose configuration](../docker-compose.yml)
