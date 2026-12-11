# BurnWatch Architecture

BurnWatch follows a **Ports and Adapters (Hexagonal)** architecture:

- **Core (`src/burnwatch/core/`)**: Pure Python functions (`aggregator`, `tiers`, `forecast`, `drivers`, `fingerprint`) with zero file I/O or network calls.
- **Ports (`src/burnwatch/ports.py`)**: Abstract interfaces (`UsageSource`, `RuleStore`, `StateStore`, `Notifier`, `SummaryWriter`, `FailureQueue`).
- **Bootstrap (`src/burnwatch/bootstrap.py`)**: Single composition root that wires either `adapters/local/` (`BURNWATCH_BACKEND=local`) or `adapters/aws/` (`BURNWATCH_BACKEND=aws`).
- **App (`src/burnwatch/app/`)**: Lambda-style `handlers.py` (`check_handler`, `config_handler`) and local `server.py` (admin API + RBAC + static dashboard).
- **Web (`src/burnwatch/web/`)**: Self-contained dashboard (`index.html`, `styles.css`, `app.js`).

## Alert Identity & Notification Lifecycle

- **Breach Identity**: `compute_breach_id(project_id, billing_period)` hashes `project_id|billing_period`, separating breach identity from notification severity and cost drivers.
- **Severity Watermark**: `StateStore` maintains `highest_sent_severity` per `(project_id, billing_period)`. A new alert is only emitted when `effective_tier` escalates above `highest_sent_severity` (including `FORECAST_CRIT` -> `CRIT`). Driver shifts or repeated runs at the same/lower severity suppress duplicate notifications while refreshing breach summaries and top drivers.
- **Durable Delivery Lifecycle (`DETECTED -> PENDING -> SENT`)**: Notifications transition atomically from `DETECTED` to `PENDING` before calling `Notifier.send()`. Channel delivery (`email_sent`, `sms_sent`) and errors are persisted on failure so retries and subsequent runs recover without losing alerts or duplicating already-delivered channels.

## CUR Accounting & Normalization

- **Metric**: Both `CsvUsageSource` and `AthenaUsageSource` aggregate `line_item_unblended_cost` (gross on-demand/usage cost before negotiated EDP/RI/SP discounts unless explicit credit/discount line items are present). Switching to `line_item_net_unblended_cost` is a separate business decision requiring schema/sample updates.
- **Negative Adjustments**: Negative amounts are accepted when `line_item_line_item_type` is a credit/refund/discount/adjustment (`Credit`, `Refund`, `EdpDiscount`, `SppDiscount`, `SavingsPlanNegation`, `BundledDiscount`, `Discount`, `Adjustment`) or when `allow_negative_adjustments=True`; untyped negative rows are rejected with a warning.
- **Deduplication & Currency**: When `identity_line_item_id` (and `identity_time_interval`) are present, duplicate CUR records are skipped with a warning. When `line_item_currency_code` is present, non-`USD` rows are skipped with a warning to prevent silent currency mixing.
- **Missing Tags & Period Filtering**: Blank `resource_tags_user_project` maps to `unassigned`; rows are filtered to `billing_period` (`YYYY-MM`) and `usage_date <= as_of`.
