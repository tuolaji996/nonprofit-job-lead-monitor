#!/usr/bin/env python3
"""Incremental job-lead monitor for nonprofit and mission-driven job boards.

The monitor intentionally avoids authenticated job portals. It reads public
feeds/pages, scores likely matches, records seen leads, and writes Markdown
reports that can be reviewed before any application is sent.
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

USER_AGENT = "Mozilla/5.0 (compatible; NonprofitJobLeadMonitor/0.1; +https://github.com/)"

DEFAULT_CONFIG: dict[str, Any] = {
    "app_dir": "/opt/nonprofit-job-lead-monitor",
    "filters": {
        "title_keywords": [
            "communication",
            "communications",
            "marketing",
            "digital",
            "content",
            "social media",
            "community engagement",
            "community mobilization",
            "engagement",
            "outreach",
            "stakeholder",
            "public affairs",
            "advocacy",
            "campaign",
            "program coordinator",
            "project coordinator",
            "coordinator",
            "specialist",
            "associate",
            "officer",
            "assistant",
            "events",
            "volunteer",
            "development",
            "fundraising",
            "donor",
            "annual giving",
            "stewardship",
            "membership",
            "research coordinator",
            "knowledge mobilization",
            "knowledge translation",
            "education coordinator",
        ],
        "negative_title_keywords": [
            "nurse",
            "physician",
            "doctor",
            "therapist",
            "clinician",
            "registered nurse",
            "social worker",
            "case manager",
            "counsellor",
            "counselor",
            "accountant",
            "chief executive",
            "executive director",
            "president",
            "vice president",
            "board member",
            "driver",
            "maintenance",
            "facilities",
        ],
        "preferred_org_keywords": [
            "foundation",
            "hospital",
            "health",
            "community",
            "charity",
            "society",
            "association",
            "centre",
            "center",
            "nonprofit",
            "non-profit",
            "services",
            "youth",
            "women",
            "food bank",
            "hospice",
            "mental health",
            "united way",
            "arts",
            "culture",
            "museum",
            "education",
            "advocacy",
            "chc",
            "clinic",
        ],
        "location_keywords": [
            "ontario",
            "toronto",
            "north york",
            "scarborough",
            "etobicoke",
            "markham",
            "richmond hill",
            "vaughan",
            "mississauga",
            "brampton",
            "oakville",
            "burlington",
            "hamilton",
            "newmarket",
            "aurora",
            "ottawa",
            "kanata",
            "nepean",
            "gatineau",
            "remote",
            "work from home",
            "hybrid",
            "from anywhere",
        ],
        "minimum_score": 10,
    },
    "sources": {
        "workinnonprofits_rss": {
            "enabled": True,
            "url": "https://workinnonprofits.ca/dynamic/job_feed_rss2.xml",
        },
        "charityvillage": {
            "enabled": True,
            "base_url": "https://www.charityvillage.com",
            "region_slug": "ontario",
            "max_pages_per_category": 3,
            "categories": [
                "communications",
                "marketing",
                "fundraising-giving",
                "community-social-services",
                "program-project-management-development",
                "event-coordination-management",
                "public-relations",
                "advocacy-campaigning",
                "member-relations",
                "writing-editorial-translation",
                "healthcare",
            ],
        },
        "workinculture": {
            "enabled": True,
            "search_url": "https://workinculture.ca/wp-json/wp/v2/search",
            "queries": [
                "communications",
                "marketing",
                "digital content",
                "social media",
                "coordinator",
                "development",
                "fundraising",
                "community engagement",
                "events",
                "program coordinator",
            ],
        },
    },
}


class Monitor:
    def __init__(self, config: dict[str, Any], app_dir: Path):
        self.config = config
        self.app_dir = app_dir
        self.state_dir = app_dir / "state"
        self.report_dir = app_dir / "reports"
        self.log_dir = app_dir / "logs"
        self.seen_path = self.state_dir / "seen.json"
        self.history_path = self.state_dir / "history.jsonl"
        self.latest_report_path = self.report_dir / "latest.md"
        self.filters = config.get("filters", {})

    def ensure_dirs(self) -> None:
        for path in [self.app_dir, self.state_dir, self.report_dir, self.log_dir]:
            path.mkdir(parents=True, exist_ok=True)

    def log(self, message: str) -> None:
        timestamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        line = f"[{timestamp}] {message}"
        print(line)
        try:
            with (self.log_dir / "monitor.log").open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass

    def fetch(self, url: str, timeout: int = 25, retries: int = 2) -> str:
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Accept-Language": "en-CA,en;q=0.9",
                    },
                )
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    charset = response.headers.get_content_charset() or "utf-8"
                    return response.read().decode(charset, errors="replace")
            except Exception as exc:  # noqa: BLE001 - log and retry public fetch failures.
                last_error = exc
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"Failed to fetch {url}: {last_error}")

    def score_text(self, text: str) -> int:
        score = 0
        title_keywords = [kw.lower() for kw in self.filters.get("title_keywords", [])]
        preferred_org_keywords = [kw.lower() for kw in self.filters.get("preferred_org_keywords", [])]
        location_keywords = [kw.lower() for kw in self.filters.get("location_keywords", [])]
        negative_keywords = [kw.lower() for kw in self.filters.get("negative_title_keywords", [])]

        for keyword in title_keywords:
            if keyword in text:
                score += 8 if keyword in {"communications", "communication", "marketing", "digital", "content", "fundraising", "donor"} else 5
        for keyword in preferred_org_keywords:
            if keyword in text:
                score += 4
        for keyword in location_keywords:
            if keyword in text:
                score += 5
        for keyword in negative_keywords:
            if keyword in text:
                score -= 25
        if "volunteer" in text and "coordinator" not in text and "volunteer engagement" not in text:
            score -= 10
        if "senior" in text or "manager" in text:
            score -= 4
        if any(word in text for word in ["assistant", "coordinator", "associate", "officer", "specialist"]):
            score += 5
        return score

    def why_fit(self, text: str) -> str:
        reasons: list[str] = []
        if any(keyword in text for keyword in ["health", "hospital", "mental health", "chc", "clinic"]):
            reasons.append("health/community communications angle")
        if any(keyword in text for keyword in ["nonprofit", "non-profit", "charity", "foundation", "association", "society"]):
            reasons.append("nonprofit/association environment")
        if any(keyword in text for keyword in ["communications", "communication", "marketing", "digital", "content", "social media"]):
            reasons.append("digital communications/marketing match")
        if any(keyword in text for keyword in ["fundraising", "donor", "annual giving", "development", "stewardship"]):
            reasons.append("donor/fundraising support angle")
        if any(keyword in text for keyword in ["community", "engagement", "outreach", "volunteer", "stakeholder"]):
            reasons.append("community/stakeholder coordination angle")
        return "; ".join(reasons[:3]) or "possible coordinator/support fit"

    def resume_angle(self, text: str) -> str:
        angles: list[str] = []
        if any(keyword in text for keyword in ["health", "hospital", "mental health", "healthcare"]):
            angles.append("foreground health communications")
        if any(keyword in text for keyword in ["community", "outreach", "engagement", "volunteer"]):
            angles.append("foreground community research and stakeholder coordination")
        if any(keyword in text for keyword in ["digital", "content", "social media", "marketing", "website"]):
            angles.append("foreground digital content, website, analytics, campaigns")
        if any(keyword in text for keyword in ["fundraising", "donor", "annual giving", "development", "stewardship"]):
            angles.append("frame analytics/content skills as donor engagement support")
        return "; ".join(angles[:3]) or "use communications + project coordination resume"

    def make_lead(
        self,
        source: str,
        title: str,
        organization: str,
        location: str,
        url: str,
        description: str = "",
        deadline: str = "",
        posted: str = "",
        apply_method: str = "Job board",
    ) -> dict[str, Any]:
        title = clean_text(title)
        organization = clean_text(organization)
        location = clean_text(location)
        description = clean_text(description)
        deadline = clean_text(deadline)
        url = normalize_url(url)
        text = f"{title} {organization} {location} {description}".lower()
        return {
            "id": lead_id(url, title, organization),
            "source": source,
            "title": title,
            "organization": organization,
            "location": location,
            "url": url,
            "description": description[:700],
            "deadline": deadline,
            "posted": posted,
            "apply_method": apply_method,
            "score": self.score_text(text),
            "why_fit": self.why_fit(text),
            "resume_angle": self.resume_angle(text),
            "found_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        }

    def is_useful(self, lead: dict[str, Any]) -> bool:
        text = f"{lead.get('title', '')} {lead.get('organization', '')} {lead.get('location', '')} {lead.get('description', '')}".lower()
        min_score = int(self.filters.get("minimum_score", 10))
        if int(lead.get("score", 0)) < min_score:
            return False
        for keyword in [kw.lower() for kw in self.filters.get("negative_title_keywords", [])]:
            if keyword in lead.get("title", "").lower():
                return False
        location_keywords = [kw.lower() for kw in self.filters.get("location_keywords", [])]
        if not any(keyword in text for keyword in location_keywords + ["ontario"]) and lead.get("source") != "CharityVillage":
            return False
        return True

    def fetch_workinnonprofits(self) -> list[dict[str, Any]]:
        source_config = self.config.get("sources", {}).get("workinnonprofits_rss", {})
        if not source_config.get("enabled", True):
            return []
        xml = self.fetch(source_config.get("url", "https://workinnonprofits.ca/dynamic/job_feed_rss2.xml"))
        root = ET.fromstring(xml)
        channel = root.find("channel")
        leads: list[dict[str, Any]] = []
        if channel is None:
            return leads
        for item in channel.findall("item"):
            title = item.findtext("title") or ""
            url = item.findtext("link") or item.findtext("guid") or ""
            description = item.findtext("description") or ""
            lead = self.make_lead(
                source="WorkInNonProfits",
                title=title,
                organization=extract_description_field(description, "Employer"),
                location=extract_description_field(description, "Location"),
                url=url,
                description=extract_description_field(description, "Type"),
                deadline=extract_description_field(description, "Deadline"),
                posted=parse_pubdate(item.findtext("pubDate") or ""),
                apply_method="WorkInNonProfits posting",
            )
            if self.is_useful(lead):
                leads.append(lead)
        return leads

    def fetch_charityvillage(self) -> list[dict[str, Any]]:
        source_config = self.config.get("sources", {}).get("charityvillage", {})
        if not source_config.get("enabled", True):
            return []
        base_url = source_config.get("base_url", "https://www.charityvillage.com")
        region_slug = source_config.get("region_slug", "ontario")
        max_pages = int(source_config.get("max_pages_per_category", 3))
        categories = source_config.get("categories", [])
        leads: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for category in categories:
            for page in range(1, max_pages + 1):
                url = f"{base_url}/jobs/{category}/{region_slug}?page={page}"
                try:
                    body = self.fetch(url)
                except Exception as exc:  # noqa: BLE001
                    self.log(f"CharityVillage fetch failed {category} p{page}: {exc}")
                    continue
                parts = re.split(r'<div title="', body)
                for part in parts[1:]:
                    title = clean_text(part.split('"', 1)[0])
                    href_match = re.search(r'<a[^>]+href="(/job/[^"]+)"[^>]*>\s*(.*?)\s*</a>', part, flags=re.I | re.S)
                    if not href_match:
                        continue
                    href = normalize_url(href_match.group(1), base_url)
                    if href in seen_urls:
                        continue
                    seen_urls.add(href)
                    org_match = re.search(r"jobTeaser_companyName[^>]*>(.*?)</div>", part, flags=re.I | re.S)
                    organization = clean_text(org_match.group(1) if org_match else "")
                    metadata = clean_text(part[:2500])
                    lead = self.make_lead(
                        source="CharityVillage",
                        title=title,
                        organization=organization,
                        location=f"{region_slug.title()} / see posting",
                        url=href,
                        description=metadata,
                        apply_method="CharityVillage posting or Quick Apply",
                    )
                    if self.is_useful(lead):
                        leads.append(lead)
                time.sleep(0.5)
        return leads

    def fetch_workinculture(self) -> list[dict[str, Any]]:
        source_config = self.config.get("sources", {}).get("workinculture", {})
        if not source_config.get("enabled", True):
            return []
        search_url = source_config.get("search_url", "https://workinculture.ca/wp-json/wp/v2/search")
        leads: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for query in source_config.get("queries", []):
            params = urllib.parse.urlencode({"search": query, "subtype": "job_listing", "per_page": 20})
            url = f"{search_url}?{params}"
            try:
                data = json.loads(self.fetch(url))
            except Exception as exc:  # noqa: BLE001
                self.log(f"WorkInCulture search failed {query}: {exc}")
                continue
            for row in data:
                if row.get("subtype") != "job_listing":
                    continue
                href = normalize_url(row.get("url") or "")
                if not href or href in seen_urls:
                    continue
                seen_urls.add(href)
                title = clean_text(row.get("title") or "")
                organization = organization_hint_from_workinculture_url(href)
                lead = self.make_lead(
                    source="WorkInCulture",
                    title=title,
                    organization=organization,
                    location="Ontario / arts-culture",
                    url=href,
                    description=f"WorkInCulture result for {query}",
                    apply_method="Employer instructions on WorkInCulture",
                )
                if self.is_useful(lead):
                    leads.append(lead)
        return leads

    def gather_all(self) -> list[dict[str, Any]]:
        all_leads: list[dict[str, Any]] = []
        for source_name, fetcher in [
            ("WorkInNonProfits", self.fetch_workinnonprofits),
            ("CharityVillage", self.fetch_charityvillage),
            ("WorkInCulture", self.fetch_workinculture),
        ]:
            try:
                leads = fetcher()
                self.log(f"{source_name}: {len(leads)} useful candidates")
                all_leads.extend(leads)
            except Exception as exc:  # noqa: BLE001
                self.log(f"{source_name}: failed: {exc}")
        output: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for lead in sorted(all_leads, key=lambda item: int(item.get("score", 0)), reverse=True):
            if lead["id"] in seen_ids:
                continue
            seen_ids.add(lead["id"])
            output.append(lead)
        return output

    def load_seen(self) -> dict[str, Any]:
        if not self.seen_path.exists():
            return {}
        try:
            return json.loads(self.seen_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def save_seen(self, seen: dict[str, Any]) -> None:
        temp_path = self.seen_path.with_suffix(".tmp")
        temp_path.write_text(json.dumps(seen, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        temp_path.replace(self.seen_path)

    def append_history(self, leads: list[dict[str, Any]]) -> None:
        if not leads:
            return
        with self.history_path.open("a", encoding="utf-8") as handle:
            for lead in leads:
                handle.write(json.dumps(lead, ensure_ascii=False) + "\n")

    def run(self, baseline: bool = False, max_report: int = 30) -> str:
        self.ensure_dirs()
        seen = self.load_seen()
        leads = self.gather_all()
        new_leads: list[dict[str, Any]] = []
        for lead in leads:
            if lead["id"] in seen:
                continue
            if not baseline:
                new_leads.append(lead)
            seen[lead["id"]] = {
                "first_seen": lead["found_at"],
                "title": lead.get("title"),
                "organization": lead.get("organization"),
                "url": lead.get("url"),
                "source": lead.get("source"),
                "score": lead.get("score"),
            }
        self.save_seen(seen)
        report_leads = [] if baseline else sorted(new_leads, key=lambda item: int(item.get("score", 0)), reverse=True)[:max_report]
        self.append_history(report_leads)
        report = render_report(report_leads, len(leads), baseline=baseline)
        stamp = dt.datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
        report_path = self.report_dir / f"job_leads_{stamp}.md"
        report_path.write_text(report, encoding="utf-8")
        self.latest_report_path.write_text(report, encoding="utf-8")
        self.log(f"Wrote report {report_path} ({len(report_leads)} new leads)")
        return report


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"<br\s*/?>", " | ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    try:
        text = text.encode("latin1").decode("utf-8")
    except Exception:  # noqa: BLE001 - best-effort mojibake cleanup.
        pass
    return text


def normalize_url(url: str, base: str | None = None) -> str:
    if not url:
        return ""
    normalized = html.unescape(url).strip()
    if base:
        normalized = urllib.parse.urljoin(base, normalized)
    parsed = urllib.parse.urlsplit(normalized)
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query = [(key, value) for key, value in query if not key.lower().startswith("utm_")]
    parsed = parsed._replace(query=urllib.parse.urlencode(query), fragment="")
    return urllib.parse.urlunsplit(parsed)


def lead_id(url: str, title: str = "", organization: str = "") -> str:
    key = normalize_url(url).lower() or f"{title}|{organization}".lower()
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def extract_description_field(description: str, label: str) -> str:
    pattern = rf"<b>\s*{re.escape(label)}\s*:?\s*</b>\s*(.*?)(?:<br\s*/?>|$)"
    match = re.search(pattern, description or "", flags=re.I | re.S)
    return clean_text(match.group(1)) if match else ""


def parse_pubdate(value: str) -> str:
    if not value:
        return ""
    try:
        return email.utils.parsedate_to_datetime(value).isoformat()
    except Exception:  # noqa: BLE001
        return clean_text(value)


def organization_hint_from_workinculture_url(url: str) -> str:
    slug = urllib.parse.urlsplit(url).path.strip("/").split("/")[-1]
    organization = slug.split("-full-time-")[0]
    organization = organization.split("-part-time-")[0]
    organization = organization.split("-contract-")[0]
    return organization.replace("-", " ").title()


def priority(lead: dict[str, Any]) -> str:
    score = int(lead.get("score", 0))
    if score >= 42:
        return "High priority apply now"
    if score >= 25:
        return "Medium priority"
    return "Stretch / optional"


def render_report(new_leads: list[dict[str, Any]], scanned_count: int, baseline: bool = False) -> str:
    now_local = dt.datetime.now().astimezone()
    lines = [
        "# Nonprofit Job Lead Monitor",
        "",
        f"- Run time: {now_local.strftime('%Y-%m-%d %H:%M:%S %Z')}",
        f"- Mode: {'baseline only, no alert' if baseline else 'incremental new leads'}",
        f"- Candidates scanned after filtering: {scanned_count}",
        f"- New useful leads: {len(new_leads)}",
        "",
    ]
    if not new_leads:
        lines.append("No new useful leads this run. Sources checked: WorkInNonProfits RSS, CharityVillage categories, WorkInCulture search API.")
        return "\n".join(lines) + "\n"

    for bucket in ["High priority apply now", "Medium priority", "Stretch / optional"]:
        bucket_leads = [lead for lead in new_leads if priority(lead) == bucket]
        if not bucket_leads:
            continue
        lines.extend([f"## {bucket}", ""])
        for index, lead in enumerate(sorted(bucket_leads, key=lambda item: int(item.get("score", 0)), reverse=True), 1):
            lines.append(f"### {index}. {lead['title']} - {lead.get('organization') or 'Organization not parsed'}")
            lines.append(f"- Location: {lead.get('location') or 'See posting'}")
            lines.append(f"- Source: {lead.get('source')} | Score: {lead.get('score')}")
            if lead.get("deadline"):
                lines.append(f"- Deadline: {lead['deadline']}")
            lines.append(f"- Link: {lead['url']}")
            lines.append(f"- Application method: {lead.get('apply_method')}")
            lines.append(f"- Why it fits: {lead.get('why_fit')}")
            lines.append(f"- Suggested resume angle: {lead.get('resume_angle')}")
            if lead.get("description"):
                lines.append(f"- Notes: {lead['description'][:260]}")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


def load_config(path: Path | None) -> dict[str, Any]:
    config = json.loads(json.dumps(DEFAULT_CONFIG))
    if not path:
        return config
    with path.open("r", encoding="utf-8") as handle:
        override = json.load(handle)
    return deep_merge(config, override)


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Incremental nonprofit job-lead monitor")
    parser.add_argument("--config", type=Path, help="Path to a JSON configuration file")
    parser.add_argument("--app-dir", type=Path, help="Override state/report directory")
    parser.add_argument("--baseline", action="store_true", help="Mark current leads as seen without reporting them as new")
    parser.add_argument("--max-report", type=int, default=30, help="Maximum new leads to include in a single report")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    app_dir = args.app_dir or Path(config.get("app_dir") or DEFAULT_CONFIG["app_dir"])
    report = Monitor(config=config, app_dir=app_dir).run(baseline=args.baseline, max_report=args.max_report)
    print(report)
