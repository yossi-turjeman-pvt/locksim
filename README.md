# LockSim

LockSim is an open-source smart access provider simulator for integration teams. It gives PMS, hospitality, and access-control developers a local environment for exercising Nuki-style API flows, webhook handling, keypad codes, and device-state changes without buying hardware or hitting production systems.

LockSim is designed as a Docker-first test bench, not a lock controller for real properties.

## Disclaimer

LockSim is an independent project. It is not affiliated with, endorsed by, sponsored by, or maintained by Nuki.

`Nuki` and related product names are trademarks of their respective owners. LockSim aims to be useful for testing Nuki-compatible integrations, but it does not claim perfect feature parity with the official Nuki platform or apps.

## What It Simulates Today

- Nuki-style API token and OAuth client-credentials flows
- Smart lock device listing, state reads, and lock actions
- Keypad auth CRUD and interactive keypad usage demos
- Device-originated activity logs and webhook delivery flows
- Configurable device settings such as timezone, location, auto-lock, unlatch duration, and keypad behavior
- Dashboard management for demo accounts, API credentials, devices, webhook registrations, request logs, and webhook deliveries
- Multi-tenant dashboard access so separate companies can manage their own demo workspaces

## What Is Intentionally Incomplete

- It focuses on the most useful integration paths first, not full platform parity
- Some Nuki-compatible behaviors are inferred from documentation and real-world observations rather than formally documented API guarantees
- Hardware-specific experiences are represented as on-screen demos, not physical lock control
- Additional provider families listed in the roadmap are not implemented yet

## Architecture

- `backend/` runs a FastAPI application that serves:
  - a Nuki-compatible simulator API on `http://localhost:3001`
  - a management API for the dashboard on `http://localhost:3002`
- `frontend/` runs a React/Vite dashboard served on `http://localhost:8080`
- `data/locksim.db` stores the local SQLite state when running via Docker

## Quickstart

### Docker

1. Clone the repository:
   ```bash
   git clone https://github.com/yossi-turjeman-pvt/locksim.git
   cd locksim
   ```
2. Create a local env file:
   ```bash
   cp .env.example .env
   ```
3. Start the stack:
   ```bash
   make up-d
   ```
4. Open the dashboard at [http://localhost:8080](http://localhost:8080)
5. Stop the stack when finished:
   ```bash
   make down
   ```

### First Run

1. Register a company/user in the dashboard.
2. Create an account and obtain an API token, or create an OAuth app if your integration uses OAuth.
3. Create a virtual smart lock.
4. Point your integration from `https://api.nuki.io` to `http://localhost:3001`.
5. Observe requests, state changes, logs, and outbound webhook deliveries in the dashboard.

## Dashboard Overview

- `Accounts`: manage demo provider accounts, API tokens, OAuth apps, and webhook registrations
- `Devices`: create virtual locks, adjust device settings, simulate keypad usage, and run interactive lock demos
- `Webhooks`: inspect outbound deliveries and payloads
- `Requests`: inspect incoming API traffic sent by your integration

## Webhook Scope

LockSim emits Nuki-style webhook payloads for the implemented feature families, including:

- `DEVICE_STATUS`
- `DEVICE_LOGS`
- `DEVICE_AUTHS`
- `DEVICE_CONFIG` for supported config changes

Webhook registration is tenant-scoped through the simulator account model, so each company can register and test its own webhook destinations independently.

## Local Development

### Backend

```bash
cd backend
pip install -e ".[dev]"
make dev
```

Run tests:

```bash
cd backend
pytest tests/ -v
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

## Roadmap

- Broader Nuki-compatible webhook/config/masterdata coverage
- Additional provider simulators
- More device-originated demos and scenario tooling

## Community

- Contributing guide: [CONTRIBUTING.md](CONTRIBUTING.md)
- Security policy: [SECURITY.md](SECURITY.md)
- Code of conduct: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- License: [LICENSE](LICENSE)
