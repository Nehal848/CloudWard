# BurnWatch Architecture

BurnWatch follows a **Ports and Adapters (Hexagonal)** architecture:

- **Core (`src/burnwatch/core/`)**: Pure Python functions (`aggregator`, `tiers`, `forecast`, `drivers`, `fingerprint`) with zero file I/O or network calls.
- **Ports (`src/burnwatch/ports.py`)**: Abstract interfaces (`UsageSource`, `RuleStore`, `StateStore`, `Notifier`, `SummaryWriter`, `FailureQueue`).
- **Bootstrap (`src/burnwatch/bootstrap.py`)**: Single composition root that wires either `adapters/local/` (`BURNWATCH_BACKEND=local`) or `adapters/aws/` (`BURNWATCH_BACKEND=aws`).
- **App (`src/burnwatch/app/`)**: Lambda-style `handlers.py` (`check_handler`, `config_handler`) and local `server.py` (admin API + RBAC + static dashboard).
- **Web (`src/burnwatch/web/`)**: Self-contained dashboard (`index.html`, `styles.css`, `app.js`).
