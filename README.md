# Nonprofit Job Lead Monitor

A lightweight incremental job-lead monitor for nonprofit, charity, foundation, association, healthcare, community, and arts/culture roles.

The tool checks public job sources, scores likely matches using configurable keywords, records jobs it has already seen, and writes Markdown reports with only newly discovered leads. It is designed for people who want a quiet job-search radar without logging into LinkedIn, Indeed, email, or applicant portals.

## What It Does

- Monitors public job boards and feeds.
- Scores roles against your target titles, locations, and organization types.
- Keeps a `seen.json` file so repeated runs report only new leads.
- Writes timestamped Markdown reports plus a `latest.md` file.
- Can run locally, on a VPS, or under `systemd` timer.
- Uses only the Python standard library.

## Current Sources

- WorkInNonProfits RSS feed
- CharityVillage public category pages
- WorkInCulture public WordPress search API

These are intentionally public, unauthenticated sources. The tool does not scrape logged-in LinkedIn or Indeed sessions.

## Quick Start

```bash
git clone https://github.com/tuolaji996/nonprofit-job-lead-monitor.git
cd nonprofit-job-lead-monitor
python3 -m pip install -e .
nonprofit-job-lead-monitor --app-dir ./data --baseline
nonprofit-job-lead-monitor --app-dir ./data
```

The first `--baseline` run records the current market without reporting every existing posting as "new." Later runs will report only newly discovered leads.

Alternatively, run directly from source without installing:

```bash
PYTHONPATH=src python3 -m job_lead_monitor --app-dir ./data --baseline
PYTHONPATH=src python3 -m job_lead_monitor --app-dir ./data
```

## Configuration

Copy `config.example.json` and adjust keywords, sources, and region settings:

```bash
cp config.example.json config.json
python3 -m job_lead_monitor --config config.json --app-dir ./data --baseline
```

Important config areas:

- `filters.title_keywords`: roles you want to surface.
- `filters.negative_title_keywords`: roles to suppress.
- `filters.preferred_org_keywords`: organization types that should score higher.
- `filters.location_keywords`: target geography and remote/hybrid terms.
- `sources.charityvillage.categories`: CharityVillage category slugs to monitor.
- `sources.charityvillage.region_slug`: region slug, for example `ontario`.

## Report Output

Reports are written under:

```text
<app-dir>/reports/job_leads_YYYYMMDD_HHMMSS.md
<app-dir>/reports/latest.md
```

State is written under:

```text
<app-dir>/state/seen.json
<app-dir>/state/history.jsonl
```

## Run On A VPS

Install the project somewhere stable:

```bash
sudo mkdir -p /opt/nonprofit-job-lead-monitor
sudo chown -R "$USER":"$USER" /opt/nonprofit-job-lead-monitor
git clone https://github.com/tuolaji996/nonprofit-job-lead-monitor.git /opt/nonprofit-job-lead-monitor/app
cd /opt/nonprofit-job-lead-monitor/app
python3 -m pip install -e .
cp config.example.json /opt/nonprofit-job-lead-monitor/config.json
nonprofit-job-lead-monitor --config /opt/nonprofit-job-lead-monitor/config.json --baseline
```

See [docs/systemd.md](docs/systemd.md) for timer setup.

## Safety Notes

- Do not put passwords, email tokens, or job-board credentials into the config file.
- This project is for lead discovery only. It does not apply to jobs, send emails, or fill forms.
- Respect each website's terms, robots policies, rate limits, and availability.
- Keep intervals gentle. A 1-3 hour timer is usually enough for job discovery.

## License

MIT
