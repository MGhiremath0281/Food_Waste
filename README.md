# AI-Powered Smart Food Waste Prediction & Management System

For college canteens, hostels, restaurants and hotels. Predicts demand, tracks inventory expiry and
waste, and routes surplus food to approved NGOs.

**Stack:** Python 3.12, Django 5.1, MySQL 8, Bootstrap 5, Chart.js, pandas, NumPy,
scikit-learn (RandomForestRegressor), joblib, Gunicorn, WhiteNoise, Docker.

> **The 12 months of history in the demo is SYNTHETIC** (randomly generated). It is flagged in the
> database (`is_synthetic`) and a banner shows in the UI. The model metrics do not describe a real kitchen.

## Run (only Docker is needed)

```bash
docker compose up --build
```

Open <http://localhost:8000>. The first start takes a few minutes. On every start the web container
automatically waits for MySQL, runs migrations, collects static files, seeds demo data and trains the
model if none exists. Seeding is idempotent, so restarts never duplicate data.

Optional: `cp .env.example .env` and edit it to change secrets, ports or buffers. Every value has a
default, so `.env` is not required for a local demo. Change `SECRET_KEY` and the DB passwords before
exposing the app anywhere.

## Demo logins

| Role | Username | Password |
|---|---|---|
| Admin | `admin` | `Admin@123` |
| Food Provider | `provider_demo` | `Provider@123` |
| NGO (approved) | `ngo_demo` | `Ngo@123` |
| NGO (approved) | `ngo_helpinghands` | `Ngo@123` |
| NGO (pending approval) | `ngo_pending` | `Ngo@123` |

Try: log in as `ngo_pending` (blocked from food), then as `admin` and approve it. Open the same
available donation as `ngo_demo` and `ngo_helpinghands`: only one can claim it.

## Modules

1. **Demand prediction** (`prediction`): inputs are date, weekday, meal, item, expected headcount, and
   holiday/exam/event flags. Past consumption is read from logs. Output is the predicted quantity and
   the recommended quantity (prediction + configurable safety buffer). Predicted vs actual is stored;
   the actual is filled in when you log that meal.
2. **Inventory** (`inventory`): ingredients with quantity, unit, cost, purchase and expiry dates,
   low-stock threshold, and menu items.
3. **Expiry alerts**: items expiring within N days, expired stock, low stock, FEFO use order and
   suggestions, on the dashboard and on `/inventory/alerts/`.
4. **Waste tracking** (`waste`): prepared / consumed / leftover / donated, daily and monthly reports,
   top wasted items.
5. **Donation** (`donation`): Available > Requested > Accepted > Collected, or Expired.
6. **Dashboard**: consumption trend, waste trend, predicted vs actual, top wasted, meals donated,
   estimated savings. Separate views for Admin, Provider and NGO.

### Donation safety rules
- Expired food is excluded from every NGO query (`safe_until > now`) the moment it lapses. A cleanup
  loop (every 60 s) and every list view also flip it to `EXPIRED`.
- Every state change is a single conditional `UPDATE ... WHERE status = <expected>`. When two NGOs
  click at once, the database lets exactly one succeed. The other gets "already requested".

### ML details
- Features: headcount, holiday/exam/event flags, weekday, weekend, month, day of month, meal, item,
  `lag_1`, `lag_7`, `roll_7` (past data only, so there is no leakage).
- **Time-based split**: the earliest ~80% of dates train, the latest ~20% test. No shuffling.
- Metrics (MAE, RMSE, R²) are reported for the Random Forest and the **7-day moving average
  baseline** at `/prediction/model/` and in the `train_model` output.
- If an item/meal has fewer than `MIN_HISTORY_DAYS` (default 14) of history, or no model exists, the
  7-day moving average is used. Each prediction records which method produced it.
- Reference run on the synthetic seed data: RF MAE 7.49 / RMSE 16.70 / R² 0.994 vs moving average
  MAE 29.72 / RMSE 65.45 / R² 0.910.

```bash
docker compose exec web python manage.py generate_synthetic_data --reset   # regenerate synthetic data
docker compose exec web python manage.py train_model                       # retrain + print metrics
```
Admins can also retrain from the **Model** page.

## Tests

```bash
docker compose --profile test run --rm tests
```
Covers prediction (fallback, buffer, time split, baseline comparison), expiry/FEFO, donation claim
logic (including a threaded race on MySQL), permissions, CSRF and waste validation.
Note: the last two fixes in this repo (an expiry rollback inside `claim_donation` and a test typo)
were made after the final full test run and have **not** been re-run.

## Database backup and restore

Run these in PowerShell, Git Bash, WSL, Linux or macOS (not `cmd.exe`).

```bash
# Backup -> ./backup.sql
docker compose exec db sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --databases "$MYSQL_DATABASE" > /tmp/backup.sql'
docker compose cp db:/tmp/backup.sql ./backup.sql

# Restore from ./backup.sql
docker compose cp ./backup.sql db:/tmp/backup.sql
docker compose exec db sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" < /tmp/backup.sql'
```
The commands avoid shell `>` redirection on the host, which breaks the encoding of the dump on
Windows PowerShell. Data lives in the `mysql_data` volume; the model file lives in `model_data`.

Reset everything (**deletes all data**): `docker compose down -v`.

## Project layout

```
config/       settings (env-driven), urls, wsgi
core/         role decorators, form mixin, health check, seed_demo, wait_for_db
accounts/     User (role), ProviderProfile, NGOProfile, NGO approval
inventory/    FoodItem, Ingredient, expiry services
prediction/   models, ml/ (features, synthetic, train, predictor), commands
waste/        WasteLog, reports
donation/     Donation, DonationRequest, state machine
dashboard/    role dashboards
templates/ static/ docker-compose.yml Dockerfile entrypoint.sh
```

## ER diagram

```mermaid
erDiagram
    USER ||--o| PROVIDER_PROFILE : has
    USER ||--o| NGO_PROFILE : has
    PROVIDER_PROFILE ||--o{ FOOD_ITEM : menu
    PROVIDER_PROFILE ||--o{ INGREDIENT : stocks
    PROVIDER_PROFILE ||--|| PREDICTION_SETTING : configures
    PROVIDER_PROFILE ||--o{ CONSUMPTION_RECORD : history
    PROVIDER_PROFILE ||--o{ PREDICTION : receives
    PROVIDER_PROFILE ||--o{ WASTE_LOG : logs
    PROVIDER_PROFILE ||--o{ DONATION : lists
    FOOD_ITEM ||--o{ CONSUMPTION_RECORD : of
    FOOD_ITEM ||--o{ PREDICTION : for
    FOOD_ITEM ||--o{ WASTE_LOG : of
    FOOD_ITEM ||--o{ DONATION : source
    MODEL_RUN ||--o{ PREDICTION : produced
    NGO_PROFILE ||--o{ DONATION : claims
    DONATION ||--o{ DONATION_REQUEST : has
    NGO_PROFILE ||--o{ DONATION_REQUEST : makes
```

Schema notes: `DonationRequest` has no unique (donation, ngo) constraint, because MySQL has no partial
indexes and an NGO may re-request after a rejection; one-claimant-at-a-time is enforced on the
`Donation` row. The safety buffer lives in `PredictionSetting`, not `ProviderProfile`.

## Screenshots

Add your own after running the app (suggested: `docs/screenshots/`).

| Screen | File |
|---|---|
| Provider dashboard | `docs/screenshots/provider-dashboard.png` |
| Predict demand | `docs/screenshots/predict.png` |
| Model metrics vs baseline | `docs/screenshots/model.png` |
| Expiry alerts | `docs/screenshots/expiry.png` |
| NGO browse | `docs/screenshots/ngo-browse.png` |
| Admin NGO approvals | `docs/screenshots/admin-ngos.png` |
