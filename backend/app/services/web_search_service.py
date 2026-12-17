"""Free, multi-source medical web search fallback (MedlinePlus + Bing + OpenFDA)."""

from __future__ import annotations

import base64
import html
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MEDLINEPLUS_API_URL = "https://wsearch.nlm.nih.gov/ws/query"
BING_SEARCH_URL = "https://www.bing.com/search"
OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_TIER1_MEDICAL_DOMAINS = (
    "medlineplus.gov",
    "nih.gov",
    "ncbi.nlm.nih.gov",
    "cdc.gov",
    "who.int",
    "fda.gov",
    "dailymed.nlm.nih.gov",
    "nhs.uk",
    "mayoclinic.org",
    "clevelandclinic.org",
    "hopkinsmedicine.org",
    "harvard.edu",
)

_TIER2_MEDICAL_DOMAINS = (
    "webmd.com",
    "healthline.com",
    "drugs.com",
    "rxlist.com",
    "medscape.com",
    "merckmanuals.com",
    "msdmanuals.com",
    "medicalnewstoday.com",
    "verywellhealth.com",
    "1mg.com",
    "practo.com",
    "apollopharmacy.in",
    "pharmeasy.in",
    "netmeds.com",
    "truemeds.in",
    "goodrx.com",
)

_CONVERSATIONAL_STOP_WORDS = frozenset({
    "a", "about", "am", "an", "and", "any", "are", "around", "be", "been",
    "can", "could", "did", "do", "does", "feel", "feeling", "find", "for",
    "from", "give", "had", "has", "have", "help", "how", "i", "in", "is",
    "it", "its", "many", "may", "me", "might", "much", "my", "near", "nearest",
    "need", "of", "on", "or", "please", "should", "some", "tell", "that",
    "the", "these", "this", "those", "to", "use", "used", "uses", "using",
    "want", "was", "were", "what", "whats", "what's", "when", "where", "which",
    "who", "why", "will", "with", "would", "you", "your",
})

_DRUG_STOP_WORDS = _CONVERSATIONAL_STOP_WORDS | frozenset({
    "adverse", "alternative", "alternatives", "brand", "cap", "caps", "capsule",
    "capsules", "child", "children", "composition", "daily", "dose", "dosage",
    "drop", "drops", "drug", "drugs", "effect", "effects", "generic", "gm",
    "gram", "grams", "inhaler", "injection", "interaction", "interactions",
    "iu", "kid", "kids", "lotion", "mcg", "medication", "medications",
    "medicine", "medicines", "mg", "ml", "ointment", "otc", "overdose", "pill",
    "pills", "pregnant", "pregnancy", "prescription", "price", "safe",
    "safety", "side", "substitute", "substitutes", "supplement", "supplements",
    "syrup", "syrups", "tab", "tabs", "tablet", "tablets", "take", "taking",
    "warning", "warnings",
})

_DRUG_QUERY_HINT_RE = re.compile(
    r"\b(?:medicine|medicines|medication|medications|drug|drugs|tablet|tablets|"
    r"capsule|capsules|syrup|syrups|pill|pills|ointment|inhaler|injection|"
    r"dosage|dose|side\s+effects?|adverse\s+effects?|contraindications?|"
    r"overdose|interactions?|mg|mcg|inderal|dolo|paracetamol|acetaminophen|"
    r"ibuprofen|aspirin|metformin|amoxicillin|azithromycin|omeprazole|"
    r"propranolol|atorvastatin|cetirizine)\b",
    re.IGNORECASE,
)


def _clean_html_text(raw: str, max_chars: int = 800) -> str:
    """Strip HTML tags/entities and collapse whitespace cleanly."""
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    text = BeautifulSoup(unescaped, "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    if max_chars > 0 and len(text) > max_chars:
        truncated = text[: max_chars - 3].rsplit(" ", 1)[0].strip()
        return f"{truncated}..." if truncated else text[:max_chars]
    return text


def _decode_bing_url(href: str) -> str:
    """Decode Bing's ``/ck/a?...&u=a1<b64>`` click-tracker redirect when present."""
    if not href:
        return ""
    if "bing.com/ck/a" in href:
        try:
            qs = parse_qs(urlparse(href).query)
            encoded = (qs.get("u") or [""])[0]
            if encoded.startswith("a1"):
                b64 = encoded[2:]
                b64 += "=" * (-len(b64) % 4)
                decoded = base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore")
                if decoded.startswith(("http://", "https://")):
                    return decoded
        except Exception:
            pass
    return href


def _normalize_url(url: str) -> str:
    """Canonicalize URL for deduplication (strip tracking params & trailing slash)."""
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ""
        qs = parse_qs(parsed.query, keep_blank_values=False)
        cleaned_qs = {
            k: v for k, v in qs.items()
            if not k.lower().startswith(("utm_", "msockid", "fbclid", "gclid"))
        }
        query_str = "&".join(
            f"{k}={vals[0]}" for k, vals in sorted(cleaned_qs.items()) if vals
        )
        path = parsed.path.rstrip("/") or "/"
        return urlunparse((
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            query_str,
            "",
        ))
    except Exception:
        return url.strip().lower()


def _domain_authority_bonus(url: str) -> float:
    """Return a relevance score bonus for known authoritative medical domains."""
    try:
        host = urlparse(url).netloc.lower()
    except Exception:
        return 0.0
    if any(host == d or host.endswith(f".{d}") for d in _TIER1_MEDICAL_DOMAINS):
        return 0.25
    if any(host == d or host.endswith(f".{d}") for d in _TIER2_MEDICAL_DOMAINS):
        return 0.15
    return 0.0


def _meaningful_tokens(query: str) -> list[str]:
    """Extract lowercase meaningful alphanumeric query tokens (excluding stop words)."""
    tokens = re.findall(r"[a-z0-9]+", (query or "").lower())
    seen: set[str] = set()
    result: list[str] = []
    for tok in tokens:
        if len(tok) < 2 or tok in _CONVERSATIONAL_STOP_WORDS or tok in seen:
            continue
        seen.add(tok)
        result.append(tok)
    return result


def _token_overlap_ratio(query_tokens: list[str], text: str) -> float:
    """Compute fraction of meaningful query tokens appearing in ``text``."""
    if not query_tokens or not text:
        return 0.0
    lowered = text.lower()
    hits = sum(1 for tok in query_tokens if tok in lowered)
    return hits / len(query_tokens)


class WebSearchService:
    """Concurrent multi-source medical web search service using free APIs."""

    def __init__(self, timeout: float = 7.0):
        self.timeout = max(1.0, float(timeout))

    @staticmethod
    def _looks_like_drug_query(query: str) -> bool:
        return bool(_DRUG_QUERY_HINT_RE.search(query or ""))

    @staticmethod
    def _extract_drug_terms(query: str) -> list[str]:
        """Extract likely drug/brand/generic token(s) from a medication query."""
        tokens = re.findall(r"[a-zA-Z][a-zA-Z\-]{1,}", query or "")
        candidates: list[str] = []
        seen: set[str] = set()
        for tok in tokens:
            low = tok.lower().strip("-")
            if len(low) < 3 or low in _DRUG_STOP_WORDS or low in seen:
                continue
            seen.add(low)
            candidates.append(low)
        return candidates[:2]

    @staticmethod
    def _build_medlineplus_terms(query: str) -> list[str]:
        """Build clean MedlinePlus search terms (handles conversational phrasing & 'or')."""
        raw = (query or "").strip()
        if not raw:
            return []

        # Split compound "X or Y" queries like "shoulder pain or leg pain" cleanly.
        parts = [p.strip() for p in re.split(r"\bor\b", raw, flags=re.IGNORECASE) if p.strip()]
        candidates: list[str] = []
        for part in parts[:2]:
            tokens = [
                t for t in re.findall(r"[a-z0-9\-]+", part.lower())
                if len(t) > 1 and t not in _CONVERSATIONAL_STOP_WORDS
            ]
            if tokens:
                phrase = " ".join(tokens[:5])
                if phrase not in candidates:
                    candidates.append(phrase)

        if not candidates:
            tokens = _meaningful_tokens(raw)
            if tokens:
                candidates.append(" ".join(tokens[:5]))

        # Always keep the first cleaned phrase and optionally a shorter 2-word core fallback.
        if candidates and len(candidates[0].split()) > 2:
            short_core = " ".join(candidates[0].split()[:2])
            if short_core not in candidates:
                candidates.append(short_core)
        return candidates[:2]

    def _search_medlineplus(self, query: str) -> list[dict]:
        """Query NIH MedlinePlus Health Topics XML API."""
        terms = self._build_medlineplus_terms(query)
        if not terms:
            return []

        query_tokens = _meaningful_tokens(query)
        results: list[dict] = []
        try:
            with httpx.Client(
                timeout=self.timeout,
                follow_redirects=True,
                headers=_DEFAULT_HEADERS,
            ) as client:
                docs: list[ET.Element] = []
                for term in terms:
                    resp = client.get(
                        MEDLINEPLUS_API_URL,
                        params={"db": "healthTopics", "term": term},
                    )
                    if resp.status_code != 200 or not resp.text.strip():
                        continue
                    root = ET.fromstring(resp.text)
                    docs = root.findall(".//document")
                    if docs:
                        break

                for idx, doc in enumerate(docs[:5]):
                    url = (doc.attrib.get("url") or "").strip()
                    if not url:
                        continue

                    title_raw = ""
                    summary_raw = ""
                    snippet_raw = ""
                    for content_el in doc.findall("content"):
                        name = content_el.attrib.get("name", "")
                        val = "".join(content_el.itertext())
                        if name == "title" and not title_raw:
                            title_raw = val
                        elif name == "FullSummary" and not summary_raw:
                            summary_raw = val
                        elif name == "snippet" and not snippet_raw:
                            snippet_raw = val

                    title = _clean_html_text(title_raw, max_chars=180) or "MedlinePlus Health Topic"
                    content = _clean_html_text(summary_raw or snippet_raw, max_chars=800)
                    if not content:
                        continue

                    overlap = _token_overlap_ratio(query_tokens, f"{title} {content}")
                    score = min(0.98, round(0.74 + 0.18 * overlap - idx * 0.03, 4))
                    results.append({
                        "title": title,
                        "url": url,
                        "content": content,
                        "relevance_score": max(0.50, score),
                        "source": "web_search",
                    })
        except Exception as exc:  # noqa: BLE001 - best-effort search
            logger.warning("MedlinePlus search failed for %r: %s", query, exc)
        return results

    def _search_bing(self, query: str) -> list[dict]:
        """Query Bing Web Search HTML and parse ``li.b_algo`` organic results."""
        cleaned_query = (query or "").strip()
        if not cleaned_query:
            return []

        query_tokens = _meaningful_tokens(cleaned_query)
        results: list[dict] = []
        try:
            with httpx.Client(
                timeout=self.timeout,
                follow_redirects=True,
                headers=_DEFAULT_HEADERS,
            ) as client:
                resp = client.get(
                    BING_SEARCH_URL,
                    params={"q": cleaned_query, "setlang": "en"},
                )
                if resp.status_code != 200 or not resp.text:
                    return []

                soup = BeautifulSoup(resp.text, "html.parser")
                items = soup.select("li.b_algo")
                for idx, item in enumerate(items[:10]):
                    link_el = item.select_one("h2 a")
                    if not link_el:
                        continue
                    title = _clean_html_text(link_el.get_text(" ", strip=True), max_chars=180)
                    url = _decode_bing_url(link_el.get("href") or "")
                    if not title or not url.startswith(("http://", "https://")):
                        continue

                    snip_el = (
                        item.select_one(".b_caption p")
                        or item.select_one("p.b_lineclamp2")
                        or item.select_one("p")
                    )
                    content = _clean_html_text(
                        snip_el.get_text(" ", strip=True) if snip_el else "",
                        max_chars=700,
                    )
                    if not content:
                        continue

                    combined_text = f"{title} {content} {url}"
                    overlap = _token_overlap_ratio(query_tokens, combined_text)
                    # Discard unrelated/off-topic pages (e.g., generic login/portal pages).
                    if query_tokens and overlap == 0.0:
                        continue

                    domain_bonus = _domain_authority_bonus(url)
                    base_score = 0.48 + 0.25 * overlap + domain_bonus - idx * 0.02
                    score = min(0.95, max(0.35, round(base_score, 4)))
                    results.append({
                        "title": title,
                        "url": url,
                        "content": content,
                        "relevance_score": score,
                        "source": "web_search",
                    })
        except Exception as exc:  # noqa: BLE001 - best-effort search
            logger.warning("Bing search failed for %r: %s", query, exc)
        return results

    def _search_openfda(self, query: str) -> list[dict]:
        """Query OpenFDA Drug Label API for structured medication indications/warnings."""
        drug_terms = self._extract_drug_terms(query)
        if not drug_terms:
            return []

        results: list[dict] = []
        try:
            with httpx.Client(
                timeout=self.timeout,
                follow_redirects=True,
                headers=_DEFAULT_HEADERS,
            ) as client:
                data: dict = {}
                used_term = drug_terms[0]
                for term in drug_terms:
                    field_query = f'openfda.brand_name:"{term}" openfda.generic_name:"{term}"'
                    resp = client.get(
                        OPENFDA_LABEL_URL,
                        params={"search": field_query, "limit": 2},
                    )
                    if resp.status_code == 404:
                        resp = client.get(
                            OPENFDA_LABEL_URL,
                            params={"search": term, "limit": 2},
                        )
                    if resp.status_code == 200:
                        parsed = resp.json()
                        if parsed.get("results"):
                            data = parsed
                            used_term = term
                            break

                for idx, item in enumerate(data.get("results", [])[:2]):
                    openfda = item.get("openfda") or {}
                    brands = openfda.get("brand_name") or []
                    generics = openfda.get("generic_name") or []
                    set_ids = openfda.get("spl_set_id") or []

                    label_parts = []
                    if brands:
                        label_parts.append(", ".join(brands[:2]))
                    if generics:
                        label_parts.append(f"({', '.join(generics[:2])})")
                    drug_heading = " ".join(label_parts).strip() or used_term.title()
                    title = f"FDA Drug Label: {drug_heading}"

                    if set_ids:
                        url = f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={set_ids[0]}"
                    else:
                        url = f"https://api.fda.gov/drug/label.json?search={used_term}&limit=2"

                    sections: list[str] = []
                    seen_labels: set[str] = set()
                    is_side_effect_q = bool(
                        re.search(r"\b(?:side\s+effects?|adverse|reaction)\b", query, re.IGNORECASE)
                    )
                    field_order = (
                        (
                            ("adverse_reactions", "Side Effects"),
                            ("boxed_warning", "Boxed Warning"),
                            ("warnings_and_cautions", "Warnings"),
                            ("warnings", "Warnings"),
                            ("indications_and_usage", "Uses"),
                            ("purpose", "Purpose"),
                            ("dosage_and_administration", "Dosage"),
                        )
                        if is_side_effect_q
                        else (
                            ("indications_and_usage", "Uses"),
                            ("purpose", "Purpose"),
                            ("dosage_and_administration", "Dosage"),
                            ("boxed_warning", "Boxed Warning"),
                            ("warnings_and_cautions", "Warnings"),
                            ("warnings", "Warnings"),
                            ("adverse_reactions", "Side Effects"),
                        )
                    )
                    for field_key, label in field_order:
                        if label in seen_labels:
                            continue
                        vals = item.get(field_key)
                        if isinstance(vals, list) and vals:
                            cleaned = _clean_html_text(str(vals[0]), max_chars=240)
                            if cleaned:
                                sections.append(f"{label}: {cleaned}")
                                seen_labels.add(label)
                        if len(sections) >= 3:
                            break

                    content = " | ".join(sections)
                    if not content:
                        continue

                    score = round(0.92 - idx * 0.04, 4)
                    results.append({
                        "title": title,
                        "url": url,
                        "content": content,
                        "relevance_score": score,
                        "source": "web_search",
                    })
        except Exception as exc:  # noqa: BLE001 - best-effort search
            logger.warning("OpenFDA search failed for %r: %s", query, exc)
        return results

    def search(
        self,
        query: str,
        max_results: int = 4,
        is_drug_query: bool = False,
    ) -> list[dict]:
        """Search MedlinePlus, Bing, and (when drug-related) OpenFDA in parallel."""
        cleaned = (query or "").strip()
        if not cleaned or max_results <= 0:
            return []

        run_openfda = bool(is_drug_query or self._looks_like_drug_query(cleaned))
        candidates: list[dict] = []

        try:
            with ThreadPoolExecutor(max_workers=3 if run_openfda else 2) as executor:
                futures = [
                    executor.submit(self._search_medlineplus, cleaned),
                    executor.submit(self._search_bing, cleaned),
                ]
                if run_openfda:
                    futures.append(executor.submit(self._search_openfda, cleaned))

                for fut in futures:
                    try:
                        items = fut.result(timeout=self.timeout + 1.5)
                        if isinstance(items, list):
                            candidates.extend(items)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Web search worker failed: %s", exc)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Web search execution failed: %s", exc)
            return []

        # Deduplicate by canonical URL, retaining the highest-scored record.
        by_url: dict[str, dict] = {}
        for item in candidates:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            norm = _normalize_url(url)
            if not norm:
                continue
            existing = by_url.get(norm)
            if existing is None or float(item.get("relevance_score", 0.0)) > float(
                existing.get("relevance_score", 0.0)
            ):
                by_url[norm] = {
                    "title": str(item.get("title") or "Medical Source"),
                    "url": url,
                    "content": str(item.get("content") or ""),
                    "relevance_score": float(item.get("relevance_score", 0.5)),
                    "source": "web_search",
                }

        ranked = sorted(
            by_url.values(),
            key=lambda x: x["relevance_score"],
            reverse=True,
        )
        return ranked[:max_results]
