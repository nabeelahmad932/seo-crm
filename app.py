#!/usr/bin/env python3
"""
SEO CRM - Manual, local-only CRM for SEO teams.
Runs on http://localhost:8787 (127.0.0.1 only, not exposed to internet).
Python 3 standard library only. Data stored in seo_crm.db (SQLite) next to this file.
"""
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import date, datetime
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "seo_crm.db")
INDEX_PATH = os.path.join(BASE_DIR, "index.html")
HOST = "127.0.0.1"
PORT = 8787
APP_VERSION = "2.0.0"
USER_AGENT = "Mozilla/5.0 (compatible; SEO-CRM-Audit/1.0)"
# Auto-update may ONLY replace these files. seo_crm.db (all user data)
# is never touched by an update.
UPDATE_ALLOWED_FILES = ("app.py", "index.html", "README.txt", "START-CRM.bat")
UPDATE_MAX_FILE_BYTES = 5_000_000
UPDATE_MANIFEST_MAX_BYTES = 200_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    client TEXT DEFAULT '',
    website TEXT DEFAULT '',
    niche TEXT DEFAULT '',
    country TEXT DEFAULT '',
    status TEXT DEFAULT 'Active',
    notes TEXT DEFAULT '',
    gsc_property TEXT DEFAULT '',
    ga4_property_id TEXT DEFAULT '',
    wp_url TEXT DEFAULT '',
    wp_username TEXT DEFAULT '',
    seller_name TEXT DEFAULT '',
    site_name TEXT DEFAULT '',
    start_date TEXT DEFAULT '',
    end_date TEXT DEFAULT '',
    client_email TEXT DEFAULT '',
    client_address TEXT DEFAULT '',
    wp_password TEXT DEFAULT '',
    site_platform TEXT DEFAULT 'WordPress',
    platform_other TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime')),
    updated_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS team (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    role TEXT DEFAULT 'SEO',
    email TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    assignee_id INTEGER REFERENCES team(id) ON DELETE SET NULL,
    category TEXT DEFAULT 'On-Page',
    priority TEXT DEFAULT 'Medium',
    status TEXT DEFAULT 'Pending',
    due_date TEXT DEFAULT '',
    description TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime')),
    updated_at TEXT DEFAULT (datetime('now','localtime')),
    completed_at TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    url TEXT NOT NULL,
    score INTEGER DEFAULT 0,
    checks TEXT DEFAULT '{}',
    issues TEXT DEFAULT '[]',
    tasks_created INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS keywords (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    keyword TEXT NOT NULL,
    volume INTEGER DEFAULT 0,
    difficulty TEXT DEFAULT '',
    position TEXT DEFAULT '',
    target_url TEXT DEFAULT '',
    cluster TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS backlinks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    source_url TEXT NOT NULL,
    target_url TEXT DEFAULT '',
    anchor TEXT DEFAULT '',
    type TEXT DEFAULT 'Guest Post',
    status TEXT DEFAULT 'Pending',
    indexed TEXT DEFAULT 'Unknown',
    date_added TEXT DEFAULT '',
    last_check TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS content (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    keyword TEXT DEFAULT '',
    assignee_id INTEGER REFERENCES team(id) ON DELETE SET NULL,
    status TEXT DEFAULT 'Idea',
    publish_date TEXT DEFAULT '',
    url TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime')),
    updated_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    month TEXT NOT NULL,
    gsc_clicks INTEGER DEFAULT 0,
    gsc_impressions INTEGER DEFAULT 0,
    gsc_avg_position TEXT DEFAULT '',
    ga4_users INTEGER DEFAULT 0,
    ga4_sessions INTEGER DEFAULT 0,
    ga4_conversions INTEGER DEFAULT 0,
    keywords_top10 INTEGER DEFAULT 0,
    backlinks_new INTEGER DEFAULT 0,
    notes TEXT DEFAULT '',
    auto_stats TEXT DEFAULT '{}',
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    type TEXT DEFAULT 'Note',
    message TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT DEFAULT ''
);
"""

# Allowed columns per table for generic CRUD (prevents SQL injection via field names)
TABLE_FIELDS = {
    "projects": ["name", "client", "website", "niche", "country", "status", "notes",
                 "gsc_property", "ga4_property_id", "wp_url", "wp_username",
                 "seller_name", "site_name", "start_date", "end_date",
                 "client_email", "client_address", "wp_password",
                 "site_platform", "platform_other"],
    "team": ["name", "role", "email"],
    "tasks": ["title", "project_id", "assignee_id", "category", "priority", "status",
              "due_date", "description"],
    "keywords": ["project_id", "keyword", "volume", "difficulty", "position",
                 "target_url", "cluster"],
    "backlinks": ["project_id", "source_url", "target_url", "anchor", "type",
                  "status", "indexed", "date_added"],
    "content": ["project_id", "title", "keyword", "assignee_id", "status",
                "publish_date", "url"],
}
REQUIRED = {
    "projects": "name", "team": "name", "tasks": "title",
    "keywords": "keyword", "backlinks": "source_url", "content": "title",
}
SETTING_KEYS = ["pagespeed_api_key", "ahrefs_api_key", "openpagerank_api_key", "bing_api_key",
                "google_ads_developer_token", "google_ads_customer_id"]
# Plain (non-secret) settings: shown as-is in the UI, not masked.
PLAIN_SETTING_KEYS = ["update_manifest_url"]


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# Columns added after first release; migrated into existing user databases.
PROJECT_NEW_COLUMNS = {
    "seller_name": "TEXT DEFAULT ''",
    "site_name": "TEXT DEFAULT ''",
    "start_date": "TEXT DEFAULT ''",
    "end_date": "TEXT DEFAULT ''",
    "client_email": "TEXT DEFAULT ''",
    "client_address": "TEXT DEFAULT ''",
    "wp_password": "TEXT DEFAULT ''",
    "site_platform": "TEXT DEFAULT 'WordPress'",
    "platform_other": "TEXT DEFAULT ''",
}


def init_db():
    conn = db()
    try:
        conn.executescript(SCHEMA)
        existing = {r[1] for r in conn.execute("PRAGMA table_info(projects)")}
        for col, decl in PROJECT_NEW_COLUMNS.items():
            if col not in existing:
                conn.execute("ALTER TABLE projects ADD COLUMN %s %s" % (col, decl))
        conn.commit()
    finally:
        conn.close()


def validate_project(data):
    """Return an error message, or None if project dates/email are valid."""
    email = str(data.get("client_email") or "").strip()
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return "Client email is not valid"
    parsed = {}
    for field, label in (("start_date", "Start date"), ("end_date", "End date")):
        value = str(data.get(field) or "").strip()
        if value:
            try:
                parsed[field] = datetime.strptime(value, "%Y-%m-%d").date()
            except ValueError:
                return "%s must be a valid date (YYYY-MM-DD)" % label
    if parsed.get("start_date") and parsed.get("end_date") \
            and parsed["end_date"] < parsed["start_date"]:
        return "End date cannot be before start date"
    return None


def rows_to_list(rows):
    return [dict(r) for r in rows]


def log_update(conn, project_id, type_, message):
    if project_id:
        conn.execute(
            "INSERT INTO updates (project_id, type, message) VALUES (?, ?, ?)",
            (project_id, type_, message),
        )


def clean_value(v):
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    return v


def to_int(v, default=0):
    try:
        if v is None or v == "":
            return default
        return int(float(str(v).replace(",", "").strip()))
    except (ValueError, TypeError):
        return default


# ---------------------------------------------------------------- audit ----
class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self.meta = {}
        self.h1 = []
        self.h2_count = 0
        self._heading = None
        self._heading_text = []
        self.canonical = ""
        self.og = {}
        self.images_total = 0
        self.images_missing_alt = 0
        self.links = []
        self.schema_count = 0
        self._in_jsonld = False
        self.text_parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
            if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
                self.schema_count += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key:
                self.meta[key] = a.get("content") or ""
                if key.startswith("og:"):
                    self.og[key] = a.get("content") or ""
        elif tag == "link":
            if (a.get("rel") or "").lower() == "canonical":
                self.canonical = a.get("href") or ""
        elif tag in ("h1", "h2"):
            self._heading = tag
            self._heading_text = []
            if tag == "h2":
                self.h2_count += 1
        elif tag == "img":
            self.images_total += 1
            if not (a.get("alt") or "").strip():
                self.images_missing_alt += 1
        elif tag == "a":
            href = (a.get("href") or "").strip()
            if href:
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2") and self._heading == tag:
            text = " ".join("".join(self._heading_text).split())
            if tag == "h1":
                self.h1.append(text)
            self._heading = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._heading:
            self._heading_text.append(data)
        if not self._skip:
            self.text_parts.append(data)


def fetch_url(url, timeout=15, max_bytes=2_000_000):
    """Return dict(status, final_url, text, error). Never raises."""
    if not re.match(r"^https?://", url or "", re.I):
        url = "https://" + (url or "")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes)
            charset = resp.headers.get_content_charset() or "utf-8"
            return {"status": resp.status, "final_url": resp.geturl(),
                    "text": raw.decode(charset, errors="replace"), "error": ""}
    except urllib.error.HTTPError as e:
        try:
            text = e.read(max_bytes).decode("utf-8", errors="replace")
        except Exception:
            text = ""
        return {"status": e.code, "final_url": url, "text": text,
                "error": "HTTP %s" % e.code}
    except Exception as e:  # DNS, timeout, SSL, bad URL...
        return {"status": 0, "final_url": url, "text": "", "error": str(e)}


# ------------------------------------------------------------- auto-update
def parse_version(value):
    parts = []
    for piece in str(value or "").strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def is_http_url(url):
    return bool(re.match(r"^https?://[^\s/]+", str(url or "").strip(), re.I))


def fetch_bytes(url, timeout=20, max_bytes=UPDATE_MAX_FILE_BYTES):
    """Download raw bytes with a hard size limit. Returns (bytes, error)."""
    if not is_http_url(url):
        return None, "Only http:// or https:// URLs are allowed: %s" % url
    req = urllib.request.Request(url.strip(), headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None, "HTTP %s while downloading %s" % (resp.status, url)
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                return None, "File is larger than the %d MB update limit: %s" % (
                    max_bytes // 1000000, url)
            return raw, ""
    except urllib.error.HTTPError as e:
        return None, "HTTP %s while downloading %s" % (e.code, url)
    except Exception as e:  # DNS, timeout, SSL, bad URL...
        return None, "Could not download %s (%s)" % (url, e)


def fetch_update_manifest(manifest_url):
    """Return (manifest_dict, error_message). Never raises."""
    raw, error = fetch_bytes(manifest_url, timeout=15,
                             max_bytes=UPDATE_MANIFEST_MAX_BYTES)
    if error:
        return None, error
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except Exception:
        return None, ("Update file (manifest) is not valid JSON. "
                      "Check the Update Manifest URL in Settings.")
    if not isinstance(manifest, dict) or not manifest.get("version"):
        return None, "Update manifest has no version. Check the manifest file."
    if not isinstance(manifest.get("files"), dict) or not manifest["files"]:
        return None, "Update manifest has no files list. Check the manifest file."
    for name in manifest["files"]:
        # Exact allow-list match also blocks path traversal (../, subfolders)
        # and protects seo_crm.db, which is never in the allow-list.
        if name not in UPDATE_ALLOWED_FILES:
            return None, ("Update manifest contains a file that is not allowed: "
                          "%s. Update cancelled, nothing was changed." % name)
    return manifest, ""


def run_audit(url):
    if not re.match(r"^https?://", url or "", re.I):
        url = "https://" + (url or "")
    parsed = urllib.parse.urlparse(url)
    origin = "%s://%s" % (parsed.scheme, parsed.netloc)
    page = fetch_url(url)
    robots = fetch_url(origin + "/robots.txt", timeout=10, max_bytes=200_000)
    sitemap = fetch_url(origin + "/sitemap.xml", timeout=10, max_bytes=500_000)
    llms = fetch_url(origin + "/llms.txt", timeout=10, max_bytes=200_000)

    p = PageParser()
    try:
        p.feed(page["text"] or "")
    except Exception:
        pass
    title = " ".join(p.title.split())
    meta_desc = (p.meta.get("description") or "").strip()
    robots_meta = (p.meta.get("robots") or "").strip()
    word_count = len(" ".join(p.text_parts).split())
    internal = external = 0
    for href in p.links:
        full = urllib.parse.urljoin(page["final_url"], href)
        host = urllib.parse.urlparse(full).netloc
        if not host or host == parsed.netloc:
            internal += 1
        else:
            external += 1

    checks = {
        "url": url, "final_url": page["final_url"], "http_status": page["status"],
        "https": page["final_url"].lower().startswith("https://"),
        "title": title, "title_length": len(title),
        "meta_description": meta_desc, "meta_description_length": len(meta_desc),
        "h1_count": len(p.h1), "h1_text": p.h1[:5], "h2_count": p.h2_count,
        "canonical": p.canonical, "robots_meta": robots_meta,
        "noindex": "noindex" in robots_meta.lower(),
        "og_title": bool(p.og.get("og:title")),
        "og_description": bool(p.og.get("og:description")),
        "og_image": bool(p.og.get("og:image")),
        "schema_jsonld_count": p.schema_count,
        "images_total": p.images_total,
        "images_missing_alt": p.images_missing_alt,
        "internal_links": internal, "external_links": external,
        "word_count": word_count,
        "viewport": bool(p.meta.get("viewport")),
        "robots_txt_status": robots["status"],
        "robots_txt_has_sitemap": "sitemap:" in (robots["text"] or "").lower(),
        "sitemap_status": sitemap["status"],
        "sitemap_url_count": (sitemap["text"] or "").lower().count("<loc>"),
        "llms_txt_status": llms["status"],
        "fetch_error": page["error"],
    }

    issues = []

    def add(category, severity, title_, detail, fix):
        issues.append({"category": category, "severity": severity,
                       "title": title_, "detail": detail, "fix": fix})

    if page["status"] == 0:
        add("Technical", "High", "Page could not be fetched",
            page["error"] or "No response from server.",
            "Check the URL, hosting and SSL, then run the audit again.")
    elif page["status"] >= 400:
        add("Technical", "High", "Page returns HTTP %s" % page["status"],
            "Search engines cannot index an error page.",
            "Fix the page so it returns HTTP 200.")
    if not checks["https"]:
        add("Technical", "High", "Site is not using HTTPS",
            "Final URL is not HTTPS.", "Install an SSL certificate and redirect HTTP to HTTPS.")
    if not title:
        add("SEO", "High", "Missing title tag", "No <title> found on the page.",
            "Add a unique title with the main keyword (50-60 characters).")
    elif len(title) < 30:
        add("SEO", "Medium", "Title tag is too short (%s chars)" % len(title), title,
            "Expand the title to 50-60 characters with the main keyword.")
    elif len(title) > 65:
        add("SEO", "Low", "Title tag is long (%s chars)" % len(title), title,
            "Shorten the title to about 50-60 characters so it is not cut in Google.")
    if not meta_desc:
        add("SEO", "Medium", "Missing meta description", "No meta description found.",
            "Write a 140-160 character meta description with the main keyword and a call to action.")
    elif len(meta_desc) < 80 or len(meta_desc) > 170:
        add("SEO", "Low", "Meta description length is %s chars" % len(meta_desc), meta_desc,
            "Keep the meta description between 140-160 characters.")
    if len(p.h1) == 0:
        add("SEO", "High", "Missing H1 heading", "No H1 found on the page.",
            "Add one H1 with the main keyword.")
    elif len(p.h1) > 1:
        add("SEO", "Medium", "Multiple H1 headings (%s)" % len(p.h1),
            "; ".join(p.h1[:5]), "Keep only one H1; change the others to H2.")
    if p.h2_count == 0:
        add("Content", "Low", "No H2 headings", "Page has no H2 structure.",
            "Break the content into sections with H2 headings.")
    if not p.canonical:
        add("Technical", "Medium", "Missing canonical tag", "No rel=canonical found.",
            "Add a self-referencing canonical URL.")
    if checks["noindex"]:
        add("Technical", "High", "Page is set to noindex", "Robots meta: " + robots_meta,
            "Remove noindex if this page should rank in Google.")
    if not (checks["og_title"] and checks["og_description"] and checks["og_image"]):
        add("SEO", "Low", "Open Graph tags incomplete",
            "og:title=%s, og:description=%s, og:image=%s" % (
                checks["og_title"], checks["og_description"], checks["og_image"]),
            "Add og:title, og:description and og:image for social sharing.")
    if p.schema_count == 0:
        add("Technical", "Medium", "No schema (JSON-LD) found",
            "No structured data on the page.",
            "Add relevant schema: Organization/LocalBusiness, FAQ, Article or Service.")
    if p.images_missing_alt:
        add("SEO", "Medium", "%s image(s) missing alt text" % p.images_missing_alt,
            "%s of %s images have no alt text." % (p.images_missing_alt, p.images_total),
            "Add short descriptive alt text with keywords where natural.")
    if internal < 3:
        add("SEO", "Medium", "Very few internal links (%s)" % internal,
            "Internal linking helps Google crawl and rank pages.",
            "Add internal links to important service/blog pages with keyword anchor text.")
    if word_count < 300:
        add("Content", "Medium", "Thin content (%s words)" % word_count,
            "Page content is short for ranking.",
            "Expand content: services, benefits, FAQs and location details.")
    if not checks["viewport"]:
        add("Design", "Medium", "Missing viewport meta tag",
            "Page may not display correctly on mobile.",
            "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.")
    if robots["status"] != 200:
        add("Technical", "Medium", "robots.txt not found (HTTP %s)" % robots["status"],
            origin + "/robots.txt", "Create a robots.txt file and allow important pages.")
    elif not checks["robots_txt_has_sitemap"]:
        add("Technical", "Low", "robots.txt has no Sitemap line",
            "Sitemap URL is not declared in robots.txt.",
            "Add 'Sitemap: %s/sitemap.xml' to robots.txt." % origin)
    if sitemap["status"] != 200:
        add("Technical", "Medium", "sitemap.xml not found (HTTP %s)" % sitemap["status"],
            origin + "/sitemap.xml", "Generate an XML sitemap and submit it in Google Search Console.")
    if llms["status"] != 200:
        add("Technical", "Low", "llms.txt not found (HTTP %s)" % llms["status"],
            origin + "/llms.txt",
            "Add an llms.txt file describing the business and key pages for AI search tools.")

    deduct = {"High": 10, "Medium": 5, "Low": 2}
    score = max(0, 100 - sum(deduct.get(i["severity"], 2) for i in issues))
    return score, checks, issues


# ------------------------------------------------------------------ CSV ----
def parse_csv(text):
    """Return list of dicts with lower-cased, stripped headers. Tolerant."""
    if not text:
        return []
    text = text.lstrip("\ufeff")
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    out = []
    for row in reader:
        clean = {}
        for k, v in (row or {}).items():
            if k is None:
                continue
            clean[str(k).strip().lower()] = (v or "").strip() if isinstance(v, str) else v
        if any(clean.values()):
            out.append(clean)
    return out


def pick(row, *names):
    for n in names:
        if row.get(n):
            return row[n]
    return ""


# --------------------------------------------------------------- reports ---
def month_bounds(month):
    """month = YYYY-MM -> (start, end_exclusive) date strings."""
    try:
        y, m = [int(x) for x in month.split("-")[:2]]
        start = date(y, m, 1)
        end = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
        return start.isoformat(), end.isoformat()
    except Exception:
        today = date.today()
        return today.replace(day=1).isoformat(), today.isoformat()


def auto_stats(conn, project_id, month):
    start, end = month_bounds(month)
    def count(sql, params):
        return conn.execute(sql, params).fetchone()[0]
    pid = project_id or 0
    return {
        "tasks_done": count(
            "SELECT COUNT(*) FROM tasks WHERE project_id=? AND status='Done' "
            "AND substr(COALESCE(NULLIF(completed_at,''), updated_at),1,10) >= ? "
            "AND substr(COALESCE(NULLIF(completed_at,''), updated_at),1,10) < ?",
            (pid, start, end)),
        "tasks_open": count(
            "SELECT COUNT(*) FROM tasks WHERE project_id=? AND status != 'Done'", (pid,)),
        "audits_run": count(
            "SELECT COUNT(*) FROM audits WHERE project_id=? "
            "AND substr(created_at,1,10) >= ? AND substr(created_at,1,10) < ?",
            (pid, start, end)),
        "content_published": count(
            "SELECT COUNT(*) FROM content WHERE project_id=? AND status='Published' "
            "AND publish_date >= ? AND publish_date < ?", (pid, start, end)),
        "backlinks_added": count(
            "SELECT COUNT(*) FROM backlinks WHERE project_id=? AND "
            "substr(COALESCE(NULLIF(date_added,''), created_at),1,10) >= ? AND "
            "substr(COALESCE(NULLIF(date_added,''), created_at),1,10) < ?",
            (pid, start, end)),
        "keywords_tracked": count(
            "SELECT COUNT(*) FROM keywords WHERE project_id=?", (pid,)),
    }


# ----------------------------------------------------------------- HTTP ----
class Handler(BaseHTTPRequestHandler):
    server_version = "SEO-CRM/1.0"

    def log_message(self, fmt, *args):
        pass  # keep console clean

    # helpers -------------------------------------------------------------
    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, content_type, filename=None):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition",
                             'attachment; filename="%s"' % filename)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8")) or {}
        except Exception:
            return {}

    def error(self, message, status=400):
        self.send_json({"ok": False, "error": message}, status)

    # routing -------------------------------------------------------------
    def do_GET(self):
        try:
            self.route("GET")
        except Exception as e:
            self.error("Server error: %s" % e, 500)

    def do_POST(self):
        try:
            self.route("POST")
        except Exception as e:
            self.error("Server error: %s" % e, 500)

    def do_PUT(self):
        try:
            self.route("PUT")
        except Exception as e:
            self.error("Server error: %s" % e, 500)

    def do_DELETE(self):
        try:
            self.route("DELETE")
        except Exception as e:
            self.error("Server error: %s" % e, 500)

    def route(self, method):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        parts = [p for p in path.split("/") if p]

        if path == "/" and method == "GET":
            if os.path.exists(INDEX_PATH):
                with open(INDEX_PATH, "rb") as f:
                    self.send_bytes(f.read(), "text/html; charset=utf-8")
            else:
                self.error("index.html missing", 404)
            return
        if not parts or parts[0] != "api":
            self.error("Not found", 404)
            return
        parts = parts[1:]  # after /api
        if not parts:
            self.error("Not found", 404)
            return

        conn = db()
        try:
            self.api(conn, method, parts, query)
        finally:
            conn.close()

    # API -----------------------------------------------------------------
    def api(self, conn, method, parts, query):
        head = parts[0]

        if head == "dashboard" and method == "GET":
            today = date.today().isoformat()
            month_start = today[:8] + "01"
            data = {
                "app_version": APP_VERSION,
                "projects": conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
                "active_projects": conn.execute(
                    "SELECT COUNT(*) FROM projects WHERE status='Active'").fetchone()[0],
                "open_tasks": conn.execute(
                    "SELECT COUNT(*) FROM tasks WHERE status != 'Done'").fetchone()[0],
                "overdue_tasks": conn.execute(
                    "SELECT COUNT(*) FROM tasks WHERE status != 'Done' "
                    "AND due_date != '' AND due_date < ?", (today,)).fetchone()[0],
                "done_this_month": conn.execute(
                    "SELECT COUNT(*) FROM tasks WHERE status='Done' AND "
                    "substr(COALESCE(NULLIF(completed_at,''), updated_at),1,10) >= ?",
                    (month_start,)).fetchone()[0],
                "keywords": conn.execute("SELECT COUNT(*) FROM keywords").fetchone()[0],
                "backlinks_live": conn.execute(
                    "SELECT COUNT(*) FROM backlinks WHERE status='Live'").fetchone()[0],
                "audits": conn.execute("SELECT COUNT(*) FROM audits").fetchone()[0],
                "recent_tasks": rows_to_list(conn.execute(
                    "SELECT t.*, p.name AS project_name, m.name AS assignee_name "
                    "FROM tasks t LEFT JOIN projects p ON p.id=t.project_id "
                    "LEFT JOIN team m ON m.id=t.assignee_id "
                    "ORDER BY t.id DESC LIMIT 10")),
                "recent_updates": rows_to_list(conn.execute(
                    "SELECT u.*, p.name AS project_name FROM updates u "
                    "LEFT JOIN projects p ON p.id=u.project_id "
                    "ORDER BY u.id DESC LIMIT 10")),
                "overdue_list": rows_to_list(conn.execute(
                    "SELECT t.*, p.name AS project_name, m.name AS assignee_name "
                    "FROM tasks t LEFT JOIN projects p ON p.id=t.project_id "
                    "LEFT JOIN team m ON m.id=t.assignee_id "
                    "WHERE t.status != 'Done' AND t.due_date != '' AND t.due_date < ? "
                    "ORDER BY t.due_date LIMIT 10", (today,))),
            }
            return self.send_json({"ok": True, "data": data})

        if head == "backup" and method == "GET":
            conn.commit()
            with open(DB_PATH, "rb") as f:
                body = f.read()
            stamp = datetime.now().strftime("%Y%m%d-%H%M")
            return self.send_bytes(body, "application/octet-stream",
                                   "seo_crm_backup_%s.db" % stamp)

        if head == "export" and method == "GET" and len(parts) == 2:
            table = parts[1].replace(".csv", "")
            if table not in ("projects", "tasks"):
                return self.error("Unknown export", 404)
            rows = rows_to_list(conn.execute("SELECT * FROM %s ORDER BY id" % table))
            if table == "projects":
                for row in rows:
                    row.pop("wp_password", None)  # never export passwords to CSV
            buf = io.StringIO()
            if rows:
                writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            return self.send_bytes(buf.getvalue().encode("utf-8"),
                                   "text/csv; charset=utf-8", table + ".csv")

        if head == "settings":
            return self.settings_api(conn, method, parts)

        if head == "update":
            return self.update_api(conn, method, parts)

        if head == "audit" and method == "POST":
            return self.create_audit(conn)

        if head == "audits":
            return self.audits_api(conn, method, parts, query)

        if head == "reports":
            return self.reports_api(conn, method, parts, query)

        if head == "updates":
            if method == "GET":
                sql = ("SELECT u.*, p.name AS project_name FROM updates u "
                       "LEFT JOIN projects p ON p.id=u.project_id")
                params = []
                if query.get("project_id"):
                    sql += " WHERE u.project_id=?"
                    params.append(to_int(query["project_id"]))
                sql += " ORDER BY u.id DESC LIMIT 200"
                return self.send_json({"ok": True,
                                       "data": rows_to_list(conn.execute(sql, params))})
            if method == "POST":
                body = self.read_json()
                if not body.get("project_id") or not (body.get("message") or "").strip():
                    return self.error("project_id and message are required")
                log_update(conn, to_int(body["project_id"]),
                           body.get("type") or "Note", body["message"].strip())
                conn.commit()
                return self.send_json({"ok": True})
            return self.error("Method not allowed", 405)

        if head in TABLE_FIELDS:
            return self.crud_api(conn, method, head, parts, query)

        return self.error("Not found", 404)

    # generic CRUD ----------------------------------------------------------
    def crud_api(self, conn, method, table, parts, query):
        fields = TABLE_FIELDS[table]
        # sub-actions
        if len(parts) == 2 and parts[1] == "import" and method == "POST":
            if table == "keywords":
                return self.import_keywords(conn)
            if table == "backlinks":
                return self.import_backlinks(conn)
            return self.error("Import not supported here", 404)
        if table == "backlinks" and len(parts) == 3 and parts[2] == "check" \
                and method == "POST":
            return self.check_backlink(conn, to_int(parts[1]))
        if table == "projects" and len(parts) == 3 and parts[2] == "detail" \
                and method == "GET":
            return self.project_detail(conn, to_int(parts[1]))

        if method == "GET" and len(parts) == 1:
            sql, params = self.list_sql(table, query)
            return self.send_json({"ok": True,
                                   "data": rows_to_list(conn.execute(sql, params))})
        if method == "GET" and len(parts) == 2:
            row = conn.execute("SELECT * FROM %s WHERE id=?" % table,
                               (to_int(parts[1]),)).fetchone()
            if not row:
                return self.error("Record not found", 404)
            return self.send_json({"ok": True, "data": dict(row)})
        if method == "POST" and len(parts) == 1:
            body = self.read_json()
            req = REQUIRED[table]
            if not str(body.get(req) or "").strip():
                return self.error("%s is required" % req)
            if table == "projects":
                err = validate_project(body)
                if err:
                    return self.error(err)
            cols = [f for f in fields if f in body]
            values = [self.coerce(f, body[f]) for f in cols]
            cur = conn.execute(
                "INSERT INTO %s (%s) VALUES (%s)" % (
                    table, ", ".join(cols), ", ".join("?" * len(cols))), values)
            new_id = cur.lastrowid
            if table == "tasks":
                self.task_side_effects(conn, new_id, body, created=True)
            if table == "projects":
                log_update(conn, new_id, "Project",
                           "Project created: %s" % body.get("name", ""))
            conn.commit()
            row = conn.execute("SELECT * FROM %s WHERE id=?" % table,
                               (new_id,)).fetchone()
            return self.send_json({"ok": True, "data": dict(row)})
        if method == "PUT" and len(parts) == 2:
            body = self.read_json()
            cols = [f for f in fields if f in body]
            if not cols:
                return self.error("Nothing to update")
            if table == "projects":
                existing = conn.execute("SELECT * FROM projects WHERE id=?",
                                        (to_int(parts[1]),)).fetchone()
                if not existing:
                    return self.error("Record not found", 404)
                merged = dict(existing)
                merged.update({f: body[f] for f in cols})
                err = validate_project(merged)
                if err:
                    return self.error(err)
            sets = ", ".join("%s=?" % c for c in cols)
            values = [self.coerce(c, body[c]) for c in cols]
            if table in ("projects", "tasks", "content"):
                sets += ", updated_at=datetime('now','localtime')"
            if table == "tasks" and body.get("status") == "Done":
                sets += ", completed_at=datetime('now','localtime')"
            elif table == "tasks" and "status" in body:
                sets += ", completed_at=''"
            values.append(to_int(parts[1]))
            cur = conn.execute("UPDATE %s SET %s WHERE id=?" % (table, sets), values)
            if cur.rowcount == 0:
                return self.error("Record not found", 404)
            if table == "tasks":
                self.task_side_effects(conn, to_int(parts[1]), body, created=False)
            conn.commit()
            row = conn.execute("SELECT * FROM %s WHERE id=?" % table,
                               (to_int(parts[1]),)).fetchone()
            return self.send_json({"ok": True, "data": dict(row)})
        if method == "DELETE" and len(parts) == 2:
            cur = conn.execute("DELETE FROM %s WHERE id=?" % table,
                               (to_int(parts[1]),))
            conn.commit()
            if cur.rowcount == 0:
                return self.error("Record not found", 404)
            return self.send_json({"ok": True})
        return self.error("Method not allowed", 405)

    def coerce(self, field, value):
        if field == "wp_password":
            return "" if value is None else str(value)
        if field in ("project_id", "assignee_id", "volume"):
            if value in ("", None):
                return None if field != "volume" else 0
            return to_int(value)
        return clean_value(value)

    def task_side_effects(self, conn, task_id, body, created):
        row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            return
        if created:
            log_update(conn, row["project_id"], "Task",
                       "Task created: %s (%s)" % (row["title"], row["category"]))
        elif body.get("status") == "Done":
            log_update(conn, row["project_id"], "Task",
                       "Task completed: %s" % row["title"])

    def list_sql(self, table, query):
        joins = {
            "tasks": ("SELECT t.*, p.name AS project_name, m.name AS assignee_name "
                      "FROM tasks t LEFT JOIN projects p ON p.id=t.project_id "
                      "LEFT JOIN team m ON m.id=t.assignee_id"),
            "keywords": ("SELECT k.*, p.name AS project_name FROM keywords k "
                         "LEFT JOIN projects p ON p.id=k.project_id"),
            "backlinks": ("SELECT b.*, p.name AS project_name FROM backlinks b "
                          "LEFT JOIN projects p ON p.id=b.project_id"),
            "content": ("SELECT c.*, p.name AS project_name, m.name AS assignee_name "
                        "FROM content c LEFT JOIN projects p ON p.id=c.project_id "
                        "LEFT JOIN team m ON m.id=c.assignee_id"),
        }
        alias = {"tasks": "t", "keywords": "k", "backlinks": "b", "content": "c"}
        sql = joins.get(table, "SELECT * FROM %s" % table)
        prefix = (alias[table] + ".") if table in alias else ""
        where, params = [], []
        for key in ("project_id", "assignee_id", "status", "category", "priority"):
            if query.get(key):
                where.append("%s%s=?" % (prefix, key))
                params.append(to_int(query[key]) if key.endswith("_id") else query[key])
        if query.get("search"):
            col = {"projects": "name", "tasks": "t.title", "keywords": "k.keyword",
                   "backlinks": "b.source_url", "content": "c.title",
                   "team": "name"}.get(table, "name")
            where.append("%s LIKE ?" % col)
            params.append("%" + query["search"] + "%")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY %sid DESC" % prefix
        return sql, params

    def project_detail(self, conn, pid):
        project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not project:
            return self.error("Project not found", 404)
        data = {
            "project": dict(project),
            "tasks": rows_to_list(conn.execute(
                "SELECT t.*, m.name AS assignee_name FROM tasks t "
                "LEFT JOIN team m ON m.id=t.assignee_id WHERE t.project_id=? "
                "ORDER BY t.id DESC", (pid,))),
            "audits": rows_to_list(conn.execute(
                "SELECT id, project_id, url, score, tasks_created, created_at "
                "FROM audits WHERE project_id=? ORDER BY id DESC", (pid,))),
            "keywords": rows_to_list(conn.execute(
                "SELECT * FROM keywords WHERE project_id=? ORDER BY volume DESC LIMIT 100",
                (pid,))),
            "backlinks": rows_to_list(conn.execute(
                "SELECT * FROM backlinks WHERE project_id=? ORDER BY id DESC LIMIT 100",
                (pid,))),
            "content": rows_to_list(conn.execute(
                "SELECT c.*, m.name AS assignee_name FROM content c "
                "LEFT JOIN team m ON m.id=c.assignee_id WHERE c.project_id=? "
                "ORDER BY c.id DESC", (pid,))),
            "updates": rows_to_list(conn.execute(
                "SELECT * FROM updates WHERE project_id=? ORDER BY id DESC LIMIT 100",
                (pid,))),
            "reports": rows_to_list(conn.execute(
                "SELECT * FROM reports WHERE project_id=? ORDER BY month DESC", (pid,))),
        }
        return self.send_json({"ok": True, "data": data})

    # audit -----------------------------------------------------------------
    def create_audit(self, conn):
        body = self.read_json()
        project_id = to_int(body.get("project_id")) or None
        url = (body.get("url") or "").strip()
        if not url and project_id:
            row = conn.execute("SELECT website FROM projects WHERE id=?",
                               (project_id,)).fetchone()
            url = (row["website"] if row else "") or ""
        if not url:
            return self.error("Website URL is required")
        score, checks, issues = run_audit(url)
        tools = body.get("tools") or ["pagespeed", "pagerank"]
        checks["pagespeed_score"] = (self.pagespeed_score(conn, url)
                                     if "pagespeed" in tools else "Not selected")
        checks["open_pagerank"] = (self.open_pagerank(conn, url)
                                   if "pagerank" in tools else "Not selected")
        cur = conn.execute(
            "INSERT INTO audits (project_id, url, score, checks, issues) "
            "VALUES (?, ?, ?, ?, ?)",
            (project_id, checks["final_url"] or url, score,
             json.dumps(checks), json.dumps(issues)))
        audit_id = cur.lastrowid
        log_update(conn, project_id, "Audit",
                   "Site audit run for %s - score %s/100, %s issue(s)" % (
                       url, score, len(issues)))
        conn.commit()
        return self.send_json({"ok": True, "data": {
            "id": audit_id, "project_id": project_id, "url": url, "score": score,
            "checks": checks, "issues": issues}})

    def pagespeed_score(self, conn, url):
        key = self.get_setting(conn, "pagespeed_api_key")
        if not key:
            return "API key not set (Settings)"
        def fetch(strategy):
            api_url = ("https://www.googleapis.com/pagespeedonline/v5/runPagespeed?"
                       + urllib.parse.urlencode({"url": url, "key": key,
                                                 "strategy": strategy})
                       + "&category=performance&category=accessibility"
                         "&category=best-practices&category=seo")
            req = urllib.request.Request(api_url, headers={"User-Agent": "SEO-CRM"})
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8", "ignore"))
            cats = data["lighthouseResult"]["categories"]
            audits = data["lighthouseResult"].get("audits", {})
            def sc(name):
                v = (cats.get(name) or {}).get("score")
                return int(round(v * 100)) if v is not None else "-"
            def metric(name):
                return (audits.get(name) or {}).get("displayValue", "-")
            return {"performance": sc("performance"),
                    "accessibility": sc("accessibility"),
                    "best_practices": sc("best-practices"),
                    "seo": sc("seo"),
                    "fcp": metric("first-contentful-paint"),
                    "lcp": metric("largest-contentful-paint"),
                    "tbt": metric("total-blocking-time"),
                    "cls": metric("cumulative-layout-shift"),
                    "speed_index": metric("speed-index")}
        try:
            return {"mobile": fetch("mobile"), "desktop": fetch("desktop")}
        except Exception as exc:
            return "PageSpeed error: %s" % exc

    def open_pagerank(self, conn, url):
        key = self.get_setting(conn, "openpagerank_api_key")
        if not key:
            return "API key not set (Settings)"
        try:
            domain = urllib.parse.urlparse(
                url if "://" in url else "https://" + url).netloc
            api_url = ("https://openpagerank.com/api/v1.0/getPageRank?domains[]="
                       + urllib.parse.quote(domain))
            req = urllib.request.Request(api_url, headers={
                "User-Agent": "SEO-CRM", "API-OPR": key})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8", "ignore"))
            row = (data.get("response") or [{}])[0]
            return row.get("page_rank_decimal", row.get("page_rank_integer", "-"))
        except Exception as exc:
            return "Open PageRank error: %s" % exc

    def audits_api(self, conn, method, parts, query):
        if method == "GET" and len(parts) == 1:
            sql = ("SELECT a.id, a.project_id, a.url, a.score, a.tasks_created, "
                   "a.created_at, p.name AS project_name FROM audits a "
                   "LEFT JOIN projects p ON p.id=a.project_id")
            params = []
            if query.get("project_id"):
                sql += " WHERE a.project_id=?"
                params.append(to_int(query["project_id"]))
            sql += " ORDER BY a.id DESC"
            return self.send_json({"ok": True,
                                   "data": rows_to_list(conn.execute(sql, params))})
        if method == "GET" and len(parts) == 2:
            row = conn.execute("SELECT * FROM audits WHERE id=?",
                               (to_int(parts[1]),)).fetchone()
            if not row:
                return self.error("Audit not found", 404)
            data = dict(row)
            data["checks"] = json.loads(data["checks"] or "{}")
            data["issues"] = json.loads(data["issues"] or "[]")
            return self.send_json({"ok": True, "data": data})
        if method == "POST" and len(parts) == 3 and parts[2] == "create-tasks":
            body = self.read_json()
            row = conn.execute("SELECT * FROM audits WHERE id=?",
                               (to_int(parts[1]),)).fetchone()
            if not row:
                return self.error("Audit not found", 404)
            issues = json.loads(row["issues"] or "[]")
            cat_map = {"SEO": "On-Page", "Content": "Content",
                       "Development": "Development", "Design": "Design",
                       "Technical": "Technical"}
            created = 0
            for issue in issues:
                conn.execute(
                    "INSERT INTO tasks (title, project_id, assignee_id, category, "
                    "priority, status, description) VALUES (?, ?, ?, ?, ?, 'Pending', ?)",
                    ("Fix: " + issue["title"], row["project_id"],
                     to_int(body.get("assignee_id")) or None,
                     cat_map.get(issue["category"], "Technical"),
                     issue["severity"] if issue["severity"] in ("High", "Medium", "Low")
                     else "Medium",
                     "%s\nFix: %s\nURL: %s" % (issue["detail"], issue["fix"], row["url"])))
                created += 1
            conn.execute("UPDATE audits SET tasks_created=1 WHERE id=?", (row["id"],))
            log_update(conn, row["project_id"], "Audit",
                       "%s task(s) created from audit issues" % created)
            conn.commit()
            return self.send_json({"ok": True, "data": {"created": created}})
        if method == "DELETE" and len(parts) == 2:
            conn.execute("DELETE FROM audits WHERE id=?", (to_int(parts[1]),))
            conn.commit()
            return self.send_json({"ok": True})
        return self.error("Method not allowed", 405)

    # imports -----------------------------------------------------------------
    def import_keywords(self, conn):
        body = self.read_json()
        project_id = to_int(body.get("project_id")) or None
        rows = parse_csv(body.get("csv_text") or "")
        if not rows:
            return self.error("No rows found in CSV. Check the file format.")
        added = skipped = 0
        for r in rows:
            keyword = pick(r, "keyword", "keywords", "search term", "query", "term")
            if not keyword:
                skipped += 1
                continue
            conn.execute(
                "INSERT INTO keywords (project_id, keyword, volume, difficulty, "
                "position, target_url, cluster) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (project_id, keyword,
                 to_int(pick(r, "volume", "search volume", "avg. monthly searches",
                             "avg monthly searches", "searches", "monthly searches")),
                 pick(r, "difficulty", "keyword difficulty", "kd", "competition"),
                 pick(r, "position", "rank", "current position", "pos"),
                 pick(r, "url", "target url", "landing page", "page"),
                 pick(r, "cluster", "group", "topic", "category")))
            added += 1
        log_update(conn, project_id, "Keywords",
                   "%s keyword(s) imported from CSV" % added)
        conn.commit()
        return self.send_json({"ok": True, "data": {"added": added, "skipped": skipped}})

    def import_backlinks(self, conn):
        body = self.read_json()
        project_id = to_int(body.get("project_id")) or None
        rows = parse_csv(body.get("csv_text") or "")
        if not rows:
            return self.error("No rows found in CSV. Check the file format.")
        added = skipped = 0
        for r in rows:
            source = pick(r, "source url", "source", "url", "referring page",
                          "backlink", "link")
            if not source:
                skipped += 1
                continue
            conn.execute(
                "INSERT INTO backlinks (project_id, source_url, target_url, anchor, "
                "type, status, indexed, date_added) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (project_id, source,
                 pick(r, "target url", "target", "destination"),
                 pick(r, "anchor", "anchor text"),
                 pick(r, "type", "link type") or "Guest Post",
                 pick(r, "status") or "Pending",
                 pick(r, "indexed") or "Unknown",
                 pick(r, "date", "date added") or date.today().isoformat()))
            added += 1
        log_update(conn, project_id, "Backlinks",
                   "%s backlink(s) imported from CSV" % added)
        conn.commit()
        return self.send_json({"ok": True, "data": {"added": added, "skipped": skipped}})

    def check_backlink(self, conn, bid):
        row = conn.execute("SELECT * FROM backlinks WHERE id=?", (bid,)).fetchone()
        if not row:
            return self.error("Backlink not found", 404)
        target = row["target_url"] or ""
        if not target and row["project_id"]:
            proj = conn.execute("SELECT website FROM projects WHERE id=?",
                                (row["project_id"],)).fetchone()
            target = (proj["website"] if proj else "") or ""
        domain = urllib.parse.urlparse(
            target if re.match(r"^https?://", target) else "https://" + target).netloc
        domain = domain.lower()
        if domain.startswith("www."):
            domain = domain[4:]
        page = fetch_url(row["source_url"], timeout=15)
        parser = PageParser()
        try:
            parser.feed(page["text"] or "")
        except Exception:
            pass
        found = False
        for href in parser.links:
            host = urllib.parse.urlparse(
                urllib.parse.urljoin(page["final_url"], href)).netloc.lower()
            if host.startswith("www."):
                host = host[4:]
            if domain and host == domain:
                found = True
                break
        if not found and domain:
            found = domain in (page["text"] or "").lower()
        result = ("Link found (%s)" % domain) if found else \
            ("Link NOT found" if page["status"] == 200 else
             "Could not fetch source page (HTTP %s %s)" % (page["status"], page["error"]))
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        conn.execute("UPDATE backlinks SET last_check=?, status=? WHERE id=?",
                     ("%s - %s" % (stamp, result),
                      "Live" if found else row["status"], bid))
        conn.commit()
        return self.send_json({"ok": True, "data": {
            "found": found, "result": result, "http_status": page["status"]}})

    # reports -----------------------------------------------------------------
    def reports_api(self, conn, method, parts, query):
        if method == "GET" and len(parts) == 1:
            sql = ("SELECT r.*, p.name AS project_name FROM reports r "
                   "LEFT JOIN projects p ON p.id=r.project_id")
            params = []
            if query.get("project_id"):
                sql += " WHERE r.project_id=?"
                params.append(to_int(query["project_id"]))
            sql += " ORDER BY r.month DESC, r.id DESC"
            data = rows_to_list(conn.execute(sql, params))
            for d in data:
                d["auto_stats"] = json.loads(d["auto_stats"] or "{}")
            return self.send_json({"ok": True, "data": data})
        if method == "POST" and len(parts) == 1:
            body = self.read_json()
            project_id = to_int(body.get("project_id")) or None
            month = (body.get("month") or "").strip() or date.today().strftime("%Y-%m")
            stats = auto_stats(conn, project_id, month)
            cur = conn.execute(
                "INSERT INTO reports (project_id, month, gsc_clicks, gsc_impressions, "
                "gsc_avg_position, ga4_users, ga4_sessions, ga4_conversions, "
                "keywords_top10, backlinks_new, notes, auto_stats) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (project_id, month, to_int(body.get("gsc_clicks")),
                 to_int(body.get("gsc_impressions")),
                 str(body.get("gsc_avg_position") or ""),
                 to_int(body.get("ga4_users")), to_int(body.get("ga4_sessions")),
                 to_int(body.get("ga4_conversions")),
                 to_int(body.get("keywords_top10")),
                 to_int(body.get("backlinks_new")) or stats["backlinks_added"],
                 (body.get("notes") or "").strip(), json.dumps(stats)))
            report_id = cur.lastrowid
            log_update(conn, project_id, "Report",
                       "Monthly report created for %s" % month)
            conn.commit()
            row = dict(conn.execute("SELECT * FROM reports WHERE id=?",
                                    (report_id,)).fetchone())
            row["auto_stats"] = json.loads(row["auto_stats"] or "{}")
            return self.send_json({"ok": True, "data": row})
        if method == "GET" and len(parts) == 3 and parts[2] == "export":
            row = conn.execute(
                "SELECT r.*, p.name AS project_name, p.website FROM reports r "
                "LEFT JOIN projects p ON p.id=r.project_id WHERE r.id=?",
                (to_int(parts[1]),)).fetchone()
            if not row:
                return self.error("Report not found", 404)
            html = report_html(dict(row))
            return self.send_bytes(html.encode("utf-8"), "text/html; charset=utf-8",
                                   "seo-report-%s.html" % row["month"])
        if method == "DELETE" and len(parts) == 2:
            conn.execute("DELETE FROM reports WHERE id=?", (to_int(parts[1]),))
            conn.commit()
            return self.send_json({"ok": True})
        return self.error("Method not allowed", 405)


    # auto-update -----------------------------------------------------------
    def update_api(self, conn, method, parts):
        manifest_url = self.get_setting(conn, "update_manifest_url").strip()
        if method == "GET" and len(parts) == 2 and parts[1] == "check":
            if not manifest_url:
                return self.send_json({"ok": True, "data": {
                    "current_version": APP_VERSION, "latest_version": None,
                    "update_available": False, "configured": False,
                    "notes": "",
                    "message": "Update Manifest URL abhi set nahi hai. "
                               "Settings mein ek dafa URL daal dein, phir "
                               "har change isi button se aa jayega."}})
            manifest, error = fetch_update_manifest(manifest_url)
            if error:
                return self.error(error)
            latest = str(manifest["version"])
            available = parse_version(latest) > parse_version(APP_VERSION)
            return self.send_json({"ok": True, "data": {
                "current_version": APP_VERSION, "latest_version": latest,
                "update_available": available, "configured": True,
                "notes": str(manifest.get("notes") or ""),
                "message": ("Naya update available hai: version " + latest)
                           if available else
                           "CRM up to date hai (version " + APP_VERSION + ")."}})
        if method == "POST" and len(parts) == 2 and parts[1] == "apply":
            if not manifest_url:
                return self.error(
                    "Update Manifest URL set nahi hai. Pehle Settings mein "
                    "manifest URL daal kar save karein.")
            manifest, error = fetch_update_manifest(manifest_url)
            if error:
                return self.error(error)
            latest = str(manifest["version"])
            if parse_version(latest) <= parse_version(APP_VERSION):
                return self.send_json({"ok": True, "data": {
                    "updated": False, "current_version": APP_VERSION,
                    "latest_version": latest,
                    "message": "CRM pehle se up to date hai (version "
                               + APP_VERSION + ")."}})
            # 1) Download and verify EVERYTHING before touching any file.
            downloads = {}
            for name, info in manifest["files"].items():
                if not isinstance(info, dict) or not info.get("url"):
                    return self.error(
                        "Update manifest mein %s ka download URL nahi hai. "
                        "Update cancelled, nothing was changed." % name)
                raw, error = fetch_bytes(str(info["url"]), timeout=30)
                if error:
                    return self.error(error + " Update cancelled, "
                                      "nothing was changed.")
                expected = str(info.get("sha256") or "").strip().lower()
                if expected and hashlib.sha256(raw).hexdigest() != expected:
                    return self.error(
                        "Downloaded %s ki checksum (sha256) match nahi hui. "
                        "Update cancelled, nothing was changed." % name)
                downloads[name] = raw
            # 2) Backup current files, then replace. Restore on any failure.
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup_dir = os.path.join(BASE_DIR, "backups",
                                      "update-" + stamp)
            try:
                os.makedirs(backup_dir, exist_ok=True)
                for name in downloads:
                    current = os.path.join(BASE_DIR, name)
                    if os.path.exists(current):
                        shutil.copy2(current, os.path.join(backup_dir, name))
                for name, raw in downloads.items():
                    target = os.path.join(BASE_DIR, name)
                    tmp = target + ".update-tmp"
                    with open(tmp, "wb") as f:
                        f.write(raw)
                    os.replace(tmp, target)
            except Exception as e:
                for name in downloads:
                    saved = os.path.join(backup_dir, name)
                    target = os.path.join(BASE_DIR, name)
                    try:
                        if os.path.exists(saved):
                            shutil.copy2(saved, target)
                        tmp = target + ".update-tmp"
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    except Exception:
                        pass
                return self.error(
                    "Update lagane mein masla hua (%s). Purani files backup "
                    "se wapis rakh di gayi hain, data safe hai." % e, 500)
            return self.send_json({"ok": True, "data": {
                "updated": True, "current_version": APP_VERSION,
                "latest_version": latest,
                "files_updated": sorted(downloads.keys()),
                "backup_folder": os.path.join("backups", "update-" + stamp),
                "message": "Update lag gaya (version " + latest + "). Ab CRM "
                           "band karke START-CRM.bat dobara chalao, nayi "
                           "changes show ho jayengi. Aap ka data "
                           "(seo_crm.db) bilkul safe hai."}})
        return self.error("Method not allowed", 405)

    # settings ------------------------------------------------------------------
    def get_setting(self, conn, key):
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else ""

    def settings_api(self, conn, method, parts):
        if method == "GET" and len(parts) == 1:
            data = {}
            for key in SETTING_KEYS:
                value = self.get_setting(conn, key)
                data[key] = ("*" * 8 + value[-4:]) if len(value) > 4 else \
                    ("****" if value else "")
                data[key + "_set"] = bool(value)
            for key in PLAIN_SETTING_KEYS:
                data[key] = self.get_setting(conn, key)
            data["app_version"] = APP_VERSION
            return self.send_json({"ok": True, "data": data})
        if method == "PUT" and len(parts) == 1:
            body = self.read_json()
            for key in SETTING_KEYS:
                if key in body and str(body[key]).strip() and \
                        not str(body[key]).startswith("*"):
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (key, str(body[key]).strip()))
            for key in PLAIN_SETTING_KEYS:
                if key in body:
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (key, str(body[key] or "").strip()))
            conn.commit()
            return self.send_json({"ok": True})
        if method == "POST" and len(parts) == 2 and parts[1] == "pagespeed-test":
            body = self.read_json()
            url = (body.get("url") or "").strip()
            if not url and body.get("project_id"):
                proj = conn.execute("SELECT website FROM projects WHERE id=?",
                                    (to_int(body["project_id"]),)).fetchone()
                url = (proj["website"] if proj else "") or ""
            if not url:
                return self.error("Website URL is required")
            if not re.match(r"^https?://", url):
                url = "https://" + url
            key = self.get_setting(conn, "pagespeed_api_key")
            api_url = ("https://www.googleapis.com/pagespeedonline/v5/runPagespeed?"
                       + urllib.parse.urlencode(
                           {"url": url, "strategy": "mobile",
                            "category": "performance", **({"key": key} if key else {})}))
            result = fetch_url(api_url, timeout=60, max_bytes=5_000_000)
            if result["status"] != 200:
                return self.send_json({"ok": False, "error":
                    "PageSpeed API error (HTTP %s). %s" % (
                        result["status"],
                        "Check the API key in Settings." if not key or
                        result["status"] in (400, 403) else result["error"])})
            try:
                data = json.loads(result["text"])
                score = data["lighthouseResult"]["categories"]["performance"]["score"]
                audits = data["lighthouseResult"].get("audits", {})
                def metric(name):
                    return (audits.get(name) or {}).get("displayValue", "-")
                return self.send_json({"ok": True, "data": {
                    "url": url, "performance_score": round((score or 0) * 100),
                    "lcp": metric("largest-contentful-paint"),
                    "cls": metric("cumulative-layout-shift"),
                    "tbt": metric("total-blocking-time"),
                    "speed_index": metric("speed-index")}})
            except Exception as e:
                return self.error("Could not read PageSpeed response: %s" % e)
        return self.error("Method not allowed", 405)


def esc(text):
    return (str(text if text is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def report_html(r):
    stats = json.loads(r.get("auto_stats") or "{}")
    rows = [
        ("Google Search Console - Clicks", r["gsc_clicks"]),
        ("Google Search Console - Impressions", r["gsc_impressions"]),
        ("Google Search Console - Average Position", r["gsc_avg_position"] or "-"),
        ("GA4 - Users", r["ga4_users"]),
        ("GA4 - Sessions", r["ga4_sessions"]),
        ("GA4 - Conversions", r["ga4_conversions"]),
        ("Keywords in Top 10", r["keywords_top10"]),
        ("New Backlinks", r["backlinks_new"]),
        ("Tasks Completed (from CRM)", stats.get("tasks_done", 0)),
        ("Tasks Still Open", stats.get("tasks_open", 0)),
        ("Audits Run (from CRM)", stats.get("audits_run", 0)),
        ("Content Published (from CRM)", stats.get("content_published", 0)),
        ("Keywords Tracked", stats.get("keywords_tracked", 0)),
    ]
    trs = "".join("<tr><td>%s</td><td><strong>%s</strong></td></tr>" % (esc(k), esc(v))
                  for k, v in rows)
    return """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>SEO Monthly Report - %s</title>
<style>body{font-family:Arial,sans-serif;max-width:800px;margin:40px auto;color:#222}
h1{color:#14532d}table{width:100%%;border-collapse:collapse}
td{border:1px solid #ddd;padding:10px}tr:nth-child(even){background:#f6f6f6}
@media print{button{display:none}}</style></head><body>
<h1>SEO Monthly Report</h1>
<p><strong>Project:</strong> %s<br><strong>Website:</strong> %s<br>
<strong>Month:</strong> %s</p>
<table>%s</table>
<p><strong>Notes:</strong><br>%s</p>
<button onclick="window.print()">Print / Save as PDF</button>
</body></html>""" % (esc(r["month"]), esc(r.get("project_name") or "-"),
                     esc(r.get("website") or "-"), esc(r["month"]), trs,
                     esc(r["notes"]).replace("\n", "<br>"))


def main():
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = "http://localhost:%s" % PORT
    print("=" * 55)
    print("  SEO CRM is running")
    print("  Open in browser:  %s" % url)
    print("  Data file:        %s" % DB_PATH)
    print("  Stop:             close this window (or Ctrl+C)")
    print("=" * 55)
    if os.environ.get("SEO_CRM_NO_BROWSER") != "1":
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSEO CRM stopped.")


if __name__ == "__main__":
    main()
