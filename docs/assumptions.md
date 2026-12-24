# Engineering Assumptions & Environment Notes

1. **Local Development Hardware Constraints:**
   - Development laptop has Intel Core i3-7020U (2C/4T), 8 GB RAM, integrated Intel HD 620 (no CUDA GPU), ~12.4 GB free disk space, and no Docker installed.
   - No local ML model training is performed; adjudication and fraud checks are deterministic, and OCR/LLM inference uses lightweight CPU-safe paths or external APIs when configured.
2. **Local Storage & Queue Fallback:**
   - `docker-compose.yml` is provided for full PostgreSQL + Redis + MinIO deployment.
   - For local development without Docker, the backend supports SQLite (`sqlite+aiosqlite` / `sqlite:///./claims.db`), local filesystem object storage (`./storage/`), and an in-process async task runner when `REDIS_URL` is not reachable or `USE_LOCAL_QUEUE=true`.
3. **Environment Configuration:**
   - The root `.env` file currently contains keys from a separate template (`MONGODB_URI`, `NEO4J_URI`, etc.). The application reads configuration from `.env.example` keys (`DATABASE_URL`, `SOAP_WSDL_URL`, `ENABLE_EVAL_ENDPOINT`, etc.) with safe defaults so local runs do not crash.
4. **M7 Change Request:**
   - Official M7 change request is not yet published; rule registry supports versioned claim types and co-pay rules behind configuration so M7 can be added cleanly without scattered conditionals.
