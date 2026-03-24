# Contributing to LockSim

Thanks for contributing to LockSim.

## Development Workflow

### Docker-first workflow

```bash
cp .env.example .env
make up-d
make down
```

### Local backend workflow

```bash
cd backend
pip install -e ".[dev]"
uvicorn locksim.main:app --reload --host 0.0.0.0 --port 3001
```

### Local frontend workflow

```bash
cd frontend
npm install
npm run dev
```

## Tests

Run backend tests before opening a pull request:

```bash
cd backend
pytest tests/ -v
```

If a change affects Docker-first onboarding, also verify:

```bash
cp .env.example .env
make up-d
curl -s http://localhost:3001/health
make down
```

## Pull Requests

- Keep changes focused and scoped
- Update docs when public behavior changes
- Add or update tests for backend behavior changes
- Call out any intentional compatibility gaps or inferred provider behavior
- Avoid bundling unrelated refactors into the same pull request

## Project Conventions

- Prefer Docker as the default runtime path
- Keep provider-facing behavior as close as practical to documented real-world APIs
- Be explicit when behavior is inferred rather than formally documented
- Do not commit local databases, secrets, or `.env` files
- Preserve tenant isolation in management routes and UI behavior

## Issues

Please include:

- what you expected
- what happened instead
- reproduction steps
- relevant API requests, webhook payloads, or screenshots when applicable
