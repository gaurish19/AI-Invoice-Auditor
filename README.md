# Invoice Auditor

## File intake and archive

Place supported invoice files in `data/incoming/`. The agent monitors this folder and processes PDF, DOCX, and common image formats (PNG, JPG/JPEG, TIFF, BMP, WebP, and GIF). After the LangGraph pipeline completes successfully, the original file is moved to `data/processed/`. A matching `<invoice-stem>.meta.json` sidecar is moved with it when present. Files that fail processing remain in `data/incoming/`; the same file bytes are not retried on every poll. Replace or modify the file to trigger another attempt. Files already present in the audit database by checksum are treated as duplicates and moved to `data/processed/` without being processed again.

The `data/processed/` folder is mounted into the agent container and created automatically if it does not exist. To use the project, create your local `.env` from `.env.example` and fill in the required credentials. Do not commit `.env`.

---

## Start the services

From this project directory, run:

```bash
docker compose up --build -d
```

Check service status and logs with:

```bash
docker compose ps
docker compose logs -f agent
```

Stop the services with:

```bash
docker compose down
```

The Postgres and Qdrant data volumes are retained when containers are stopped. Use `docker compose down -v` only when you intentionally want to delete those database/vector-store volumes.


## Run the archive tests

The file movement and collision-handling tests can be run without starting Docker:

```bash
python -m unittest discover -s agent/tests -v
```
