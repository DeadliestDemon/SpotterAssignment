# Spotter Fuel Route API

Django API that imports fuel-station prices, geocodes stations once, builds a
US driving route, finds nearby stations with PostGIS, and returns a
cost-effective fuel plan.

## Requirements

- Docker with Docker Compose
- OpenRouteService API key for routing
- Google Maps API key with billing and the Geocoding API enabled

## Environment

Create the local environment file:

```bash
cp .env.example .env
```

Set these values in `.env`:

```env
DATABASE_URL=postgis://spotter@db:5432/spotter
POSTGRES_DB=spotter
POSTGRES_USER=spotter
POSTGRES_PASSWORD=choose-a-password
OPENROUTESERVICE_API_KEY=your-openrouteservice-key
GOOGLE_MAPS_API_KEY=your-google-maps-key
DEBUG=true
SECRET_KEY=choose-a-long-random-secret
```

`POSTGRES_PASSWORD` is the database password used by both PostgreSQL and
Django. Do not commit `.env`.

For `GOOGLE_MAPS_API_KEY`, create a Google Cloud API key rather than an OAuth
client ID or map ID. Enable the **Geocoding API** in the same project, attach a
billing account, and ensure the key's API restrictions allow the Geocoding
API. Server-side geocoding cannot use a browser-only HTTP referrer restriction.

After changing `.env`, recreate the web container so it receives the new
value:

```bash
docker compose up -d --force-recreate web
```

## Start The Stack

Build and start Django and PostGIS:

```bash
docker compose up -d --build
```

Check container status:

```bash
docker compose ps
```

View application logs:

```bash
docker compose logs -f web
```

Stop the stack without deleting database data:

```bash
docker compose down
```

## Database

PostgreSQL data is stored in the Docker volume:

```text
spotter_db_data
```

Normal rebuilds and `docker compose down` preserve this volume. Avoid
`docker compose down -v` unless the database should be deleted.

Apply migrations:

```bash
docker compose exec web python manage.py migrate
```

Open a PostgreSQL shell:

```bash
docker compose exec db sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

### DBeaver

The database is exposed only on the local machine:

```text
Host: localhost
Port: 5432
Database: value of POSTGRES_DB
Username: value of POSTGRES_USER
Password: value of POSTGRES_PASSWORD
```

JDBC URL:

```text
jdbc:postgresql://localhost:5432/<POSTGRES_DB>
```

## Import Fuel Stations

The included CSV can be imported with:

```bash
docker compose exec web python manage.py import_fuel_stations \
  "fuel-prices-for-be-assessment - fuel-prices-for-be-assessment.csv"
```

The import is idempotent. It groups rows by OPIS Truckstop ID, keeps the
longest address and lowest valid price, and preserves existing coordinates.

## Geocode Fuel Stations

Geocode all stations marked `PENDING` using Google Maps:

```bash
docker compose exec web python manage.py geocode_fuel_stations
```

Retry every station marked `FAILED` without processing existing `PENDING`
stations:

```bash
docker compose exec web python manage.py geocode_fuel_stations \
  --failed-only
```

Retry `FAILED` and interrupted `PROCESSING` stations together with the normal
`PENDING` queue:

```bash
docker compose exec web python manage.py geocode_fuel_stations \
  --retry-failed
```

Set a different batch size:

```bash
docker compose exec web python manage.py geocode_fuel_stations \
  --batch-size 50
```

Follow per-request geocoding logs:

```bash
tail -f logs/geocoding.log
```

## API

Health check:

```text
GET http://localhost:8000/health
```

Fuel plan:

```bash
curl -X POST http://localhost:8000/api/v1/fuel-plan \
  -H "Content-Type: application/json" \
  -d '{"start":"Chicago, IL","finish":"Dallas, TX"}'
```

The response contains:

- Route distance and GeoJSON geometry
- Total gallons required
- Selected fuel stops with OPIS IDs and mile markers
- Gallons and cost per stop
- Total fuel cost
- Map markers for selected stops

Fuel planning uses these fixed assumptions:

```text
Vehicle range: 500 miles
Fuel economy: 10 MPG
Tank size: 50 gallons
Starting tank: full
Route corridor: 5 miles
```

Routes are cached for one hour by normalized start and finish locations.

## Tests

Run the fast test suite:

```bash
docker compose run --rm web pytest -q
```

These tests use in-memory SQLite and do not exercise PostGIS.

Run PostGIS integration tests:

```bash
docker compose run --rm \
  -e DJANGO_SETTINGS_MODULE=config.settings \
  web pytest tests/postgis -v
```

Run every test against PostGIS:

```bash
docker compose run --rm \
  -e DJANGO_SETTINGS_MODULE=config.settings \
  web pytest -v
```

Run Django's system check:

```bash
docker compose run --rm web python manage.py check
```

## Useful Commands

Restart the web service:

```bash
docker compose restart web
```

Rebuild after dependency or Dockerfile changes:

```bash
docker compose up -d --build
```

Open a shell in the running web container:

```bash
docker compose exec web bash
```
