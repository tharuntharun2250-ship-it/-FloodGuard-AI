
import json
import hashlib
import re
import time
import threading
import xml.etree.ElementTree as ET

from pathlib import Path
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin, parse_qs
from urllib.request import (
    Request, build_opener, HTTPRedirectHandler
)
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor

FEED = (
    "https://sachet.ndma.gov.in/"
    "cap_public_website/rss/rss_tamil.xml"
)

CAP = (
    "https://sachet.ndma.gov.in/"
    "cap_public_website/FetchXMLFile"
)

PORTAL = "https://sachet.ndma.gov.in/"

CACHE = Path(__file__).resolve().parent / ".cache" / "sachet"
NS = {"c": "urn:oasis:names:tc:emergency:cap:1.2"}
LOCK = threading.Lock()
TTL = 300
MAX_DOCUMENTS = 20


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = build_opener(NoRedirect())


def now():
    return datetime.now(timezone.utc)


def fetch(url):

    CACHE.mkdir(parents=True, exist_ok=True)

    key = hashlib.sha256(url.encode()).hexdigest()
    path = CACHE / (key + ".json")
    cached = {}

    try:
        cached = json.loads(path.read_text(encoding="utf-8"))

        age = time.time() - float(cached["checked_at"])

        if 0 <= age <= TTL:
            return cached["body"]

    except (OSError, ValueError, TypeError, KeyError):
        cached = {}

    headers = {
        "Accept": "application/xml,text/xml,text/html",
        "User-Agent": "FloodGuard-AI"
    }

    if cached.get("etag"):
        headers["If-None-Match"] = cached["etag"]

    try:
        response = OPENER.open(
            Request(url, headers=headers),
            timeout=15
        )

        with response:
            raw = response.read(2000001)

            if len(raw) > 2000000:
                raise ValueError("Response too large")

            cached = {
                "body": raw.decode("utf-8-sig"),
                "etag": response.headers.get("ETag")
            }

    except HTTPError as error:
        if error.code != 304 or "body" not in cached:
            raise

    cached["checked_at"] = time.time()

    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(cached),
        encoding="utf-8"
    )
    temporary.replace(path)

    return cached["body"]


class FeedParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.extend(
                value for key, value in attrs
                if key == "href" and value
            )


def official_link(href):

    url = urlsplit(urljoin(FEED, href))

    if (
        url.scheme != "https"
        or url.hostname != "sachet.ndma.gov.in"
        or url.port not in (None, 443)
        or url.username
        or url.password
        or url.path != "/cap_public_website/FetchXMLFile"
    ):
        return None

    params = parse_qs(url.query)

    if set(params) != {"identifier"}:
        return None

    ids = params["identifier"]

    if len(ids) != 1 or not re.fullmatch(r"\d{6,30}", ids[0]):
        return None

    return CAP + "?identifier=" + ids[0]


def extract_links(body):

    if "tamil nadu" not in body.lower():
        raise ValueError("Unexpected state feed")

    links = []

    try:
        root = ET.fromstring(body)

        if root.tag.rsplit("}", 1)[-1] == "rss":
            for item in root.findall(".//item"):
                links.append(item.findtext("link", ""))

        else:
            raise ValueError("HTML feed")

    except (ET.ParseError, ValueError):
        parser = FeedParser()
        parser.feed(body)
        links = parser.links

    valid = [
        official_link(link)
        for link in links
        if "FetchXMLFile" in link
    ]

    return list(dict.fromkeys(
        link for link in valid if link
    ))


def timestamp(value):

    if not value:
        return None

    try:
        result = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
        return result if result.tzinfo else None
    except ValueError:
        return None


def parse_cap(url):

    body = fetch(url)

    if "<!DOCTYPE" in body.upper() or "<!ENTITY" in body.upper():
        raise ValueError("Unsupported XML declaration")

    root = ET.fromstring(body)

    if root.tag != "{" + NS["c"] + "}alert":
        raise ValueError("Invalid CAP document")

    def text(node, field):
        return node.findtext("c:" + field, "", NS).strip()

    if (
        text(root, "status") != "Actual"
        or text(root, "scope") != "Public"
    ):
        return [], []

    sender = text(root, "sender")
    identifier = text(root, "identifier")
    message_type = text(root, "msgType")
    sent = timestamp(text(root, "sent"))

    if not sender or not identifier or not sent or sent > now():
        raise ValueError("Invalid alert metadata")

    references = []

    if message_type in ("Update", "Cancel"):

        value = text(root, "references")

        if not value:
            raise ValueError("Missing update references")

        for item in value.split():
            parts = item.split(",")

            if len(parts) != 3:
                raise ValueError("Invalid alert reference")

            references.append((parts[0], parts[1]))

    if message_type not in ("Alert", "Update"):
        return [], references

    records = []

    for info in root.findall("c:info", NS):

        effective_text = text(info, "effective")
        effective = (
            timestamp(effective_text)
            if effective_text else sent
        )

        expires = timestamp(text(info, "expires"))

        areas = [
            text(area, "areaDesc")
            for area in info.findall("c:area", NS)
        ]

        records.append({
            "identifier": identifier,
            "sender": sender,
            "message_type": message_type,
            "language": text(info, "language"),
            "event": text(info, "event"),
            "severity": text(info, "severity"),
            "urgency": text(info, "urgency"),
            "certainty": text(info, "certainty"),
            "headline": text(info, "headline"),
            "description": text(info, "description"),
            "instruction": text(info, "instruction"),
            "areas": areas,
            "sent": sent.isoformat(),
            "effective": effective.isoformat() if effective else None,
            "expires": expires.isoformat() if expires else None,
            "source_url": url
        })

    if not records:
        raise ValueError("Missing CAP information")

    return records, references


def classify(record, superseded, partial, time_now):

    identity = (record["sender"], record["identifier"])

    if identity in superseded:
        return "Superseded or cancelled"

    effective = timestamp(record["effective"])
    expires = timestamp(record["expires"])

    if not effective or not expires or expires <= effective:
        return "Validity unknown"

    if expires <= time_now:
        return "Expired"

    if partial:
        return "Current status unconfirmed"

    if effective > time_now:
        return "Not yet effective"

    return "Within stated validity period"


def get_tamil_alerts():

    with LOCK:

        try:
            links = extract_links(fetch(FEED))

        except Exception:
            return {
                "status": "unavailable",
                "source": "NDMA SACHET",
                "portal": PORTAL,
                "records": [],
                "checked_at": now().isoformat(),
                "message": (
                    "Official feed unavailable. "
                    "Current warning status is unknown."
                )
            }

        partial = len(links) > MAX_DOCUMENTS
        records = []
        superseded = set()
        failures = 0

        def retrieve(link):
            try:
                return parse_cap(link)
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=3) as pool:
            for result in pool.map(
                retrieve, links[:MAX_DOCUMENTS]
            ):
                if result is None:
                    failures += 1
                else:
                    items, refs = result
                    records.extend(items)
                    superseded.update(refs)

        partial = partial or failures > 0

        checked = now()

        for record in records:
            record["validity"] = classify(
                record, superseded, partial, checked
            )

        records.sort(
            key=lambda record: timestamp(record["sent"]),
            reverse=True
        )

        return {
            "status": "partial" if partial else "available",
            "source": "NDMA SACHET",
            "portal": PORTAL,
            "checked_at": checked.isoformat(),
            "feed_records": len(links),
            "failed_documents": failures,
            "records": records,
            "message": (
                "Feed coverage is limited. Missing alerts "
                "must not be interpreted as an all-clear."
            )
        }
