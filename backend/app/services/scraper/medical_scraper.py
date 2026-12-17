from __future__ import annotations

import json
import re
from typing import Optional
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup, Tag


class MedicalScraper:
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.5",
        "Origin": "https://www.1mg.com",
        "Referer": "https://www.1mg.com/",
    }

    CONVERSATIONAL_STOP_WORDS = {
        "what", "is", "are", "was", "were", "be", "been", "being",
        "the", "a", "an", "of", "for", "in", "on", "at", "to", "from", "by",
        "with", "without", "about", "tell", "me", "us", "you", "i", "we",
        "they", "he", "she", "it", "my", "your", "our", "their", "this",
        "that", "these", "those", "and", "or", "but", "if", "so", "as",
        "how", "why", "when", "where", "which", "who", "whom", "can", "could",
        "should", "would", "may", "might", "shall", "will", "do", "does",
        "did", "has", "have", "had", "need", "want", "know", "please", "help",
        "any", "some", "take", "taking", "taken", "give", "giving", "find",
        "check", "search", "explain", "describe", "info", "information",
        "details", "detail", "used", "work", "works", "working", "good",
        "bad", "safe", "safety", "mean", "means", "meaning", "there", "here",
    }

    DOSAGE_AND_INTENT_WORDS = {
        "tablet", "tablets", "tab", "tabs", "pill", "pills", "capsule",
        "capsules", "cap", "caps", "syrup", "drops", "drop", "ointment",
        "cream", "gel", "injection", "injections", "medicine", "medicines",
        "medication", "medications", "drug", "drugs", "uses", "use", "usage",
        "side", "effects", "effect", "dose", "dosage", "doses", "benefits",
        "benefit", "price", "cost", "composition", "alternative",
        "alternatives", "substitute", "substitutes", "precaution",
        "precautions", "warning", "warnings", "advice", "tips", "review",
        "reviews", "indication", "indications",
    }

    UNIT_TOKENS = {"mg", "mcg", "ml", "g", "gm", "iu", "kg", "l"}

    SECTION_HEADING_MAP = {
        "product introduction": "about",
        "product summary": "about",
        "information about": "about",
        "about": "about",
        "uses of": "uses",
        "uses": "uses",
        "benefits of": "uses",
        "how to use": "how_to_use",
        "dosage": "how_to_use",
        "how it work": "how_it_works",
        "works": "how_it_works",
        "common side effect": "side_effects",
        "side effect": "side_effects",
        "safety advice": "safety_advice",
        "warning": "safety_advice",
        "precaution": "safety_advice",
        "quick tips": "expert_advice",
        "expert advice": "expert_advice",
    }

    def __init__(self):
        self.client = httpx.Client(headers=self.HEADERS, timeout=30, follow_redirects=True)

    @staticmethod
    def _clean_html_fragment(raw_html: str) -> list[str]:
        """Convert an HTML fragment into clean, deduplicated text items."""
        if not raw_html:
            return []
        soup = BeautifulSoup(raw_html, "html.parser")
        items = []
        seen = set()

        li_tags = soup.find_all("li")
        if li_tags:
            # Capture any leading paragraph/intro before the list as well
            for child in soup.children:
                if isinstance(child, Tag):
                    if child.name in ("ul", "ol"):
                        continue
                    if child.find(["ul", "ol"]):
                        clone = BeautifulSoup(str(child), "html.parser")
                        for lst in clone.find_all(["ul", "ol"]):
                            lst.decompose()
                        txt = re.sub(r"\s+", " ", clone.get_text(" ", strip=True)).strip()
                        if len(txt) > 10 and txt.lower() not in seen:
                            seen.add(txt.lower())
                            items.append(txt)
                        continue
                    txt = re.sub(r"\s+", " ", child.get_text(" ", strip=True)).strip()
                else:
                    txt = re.sub(r"\s+", " ", str(child)).strip()
                if len(txt) > 10 and txt.lower() not in seen:
                    seen.add(txt.lower())
                    items.append(txt)
            for li in li_tags:
                txt = re.sub(r"\s+", " ", li.get_text(" ", strip=True)).strip()
                if txt and txt.lower() not in seen:
                    seen.add(txt.lower())
                    items.append(txt)
            return items

        blocks = soup.find_all(["p", "div"])
        if blocks:
            for block in blocks:
                if block.find(["p", "div"]):
                    continue
                txt = re.sub(r"\s+", " ", block.get_text(" ", strip=True)).strip()
                if len(txt) > 3 and txt.lower() not in seen:
                    seen.add(txt.lower())
                    items.append(txt)
        if not items:
            txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
            if txt:
                items.append(txt)
        return items

    @staticmethod
    def _extract_initial_state(html: str) -> Optional[dict]:
        """Extract window.__INITIAL_STATE__ JSON object from 1mg SSR HTML."""
        match = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*\})", html)
        if not match:
            return None
        raw = match.group(1).split("window.__STATUS_CODE__")[0].strip().rstrip(";")
        try:
            return json.loads(raw)
        except Exception:
            return None

    def _strip_strength(self, drug_name: str) -> str:
        """Remove numeric strength and unit tokens (e.g., 'Inderal 650' -> 'Inderal')."""
        tokens = drug_name.strip().split()
        kept = []
        for tok in tokens:
            low = tok.lower()
            if re.fullmatch(r"\d+(?:\.\d+)?(?:mg|mcg|ml|g|gm|iu|%)?", low):
                continue
            if low in self.UNIT_TOKENS:
                continue
            kept.append(tok)
        return " ".join(kept).strip() or drug_name.strip()

    @staticmethod
    def _extract_requested_strength(drug_name: str) -> Optional[str]:
        """Extract numeric strength (e.g., '650' from 'Inderal 650') if present."""
        match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:mg|mcg|ml|g|gm|iu|%)?\b", drug_name, re.I)
        return match.group(1) if match else None

    @staticmethod
    def _matches_requested_strength(details: dict, strength: str) -> bool:
        """Check whether a drug's name or composition matches the requested numeric strength."""
        if not strength:
            return True
        pattern = re.compile(
            rf"(?<![\d.]){re.escape(strength)}(?:\s*(?:mg|mcg|ml|g|gm|iu|%))?\b",
            re.I,
        )
        haystack = " ".join(
            part for part in [details.get("name", ""), details.get("composition", "")] if part
        )
        return bool(pattern.search(haystack))

    def _fetch_suggestions(self, query: str) -> list[dict]:
        """Query 1mg autocomplete suggestions API."""
        url = f"https://www.1mg.com/api/v1/search/suggestions?name={quote_plus(query)}"
        resp = self.client.get(url, headers={**self.HEADERS, "Accept": "application/json"})
        if resp.status_code != 200:
            return []
        return resp.json().get("results", []) or []

    def _scrape_search_all_links(self, query: str) -> list[dict]:
        """Fallback: inspect 1mg search/all HTML for /drugs/ or /generics/ links."""
        url = f"https://www.1mg.com/search/all?name={quote_plus(query)}"
        resp = self.client.get(url, headers={**self.HEADERS, "Accept": "text/html"})
        if resp.status_code != 200:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        candidates = []
        seen_urls = set()

        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "/drugs/" not in href and "/generics/" not in href:
                continue
            full_url = f"https://www.1mg.com{href}" if href.startswith("/") else href
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            label = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            if not label:
                slug = href.rstrip("/").split("/")[-1]
                label = re.sub(r"-\d+$", "", slug).replace("-", " ").title()
            candidates.append({
                "name": label,
                "url": full_url,
                "type": "generic" if "/generics/" in href else "drug",
            })

        if not candidates:
            for path in re.findall(r"/(?:drugs|generics)/[a-zA-Z0-9-]+", resp.text):
                full_url = f"https://www.1mg.com{path}"
                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)
                slug = path.split("/")[-1]
                label = re.sub(r"-\d+$", "", slug).replace("-", " ").title()
                candidates.append({
                    "name": label,
                    "url": full_url,
                    "type": "generic" if "/generics/" in path else "drug",
                })
        return candidates

    def _collect_candidates_from_suggestions(self, raw_results: list[dict]) -> tuple[list[dict], list[str]]:
        """Extract /drugs/ and /generics/ candidates plus /search/all query suggestions."""
        candidates = []
        query_suggestions = []
        for r in raw_results:
            url_path = (r.get("url_path") or "").strip()
            raw_label = r.get("label") or r.get("name", "")
            clean_label = re.sub(r"<[^>]+>", "", raw_label).strip()
            if not url_path or not clean_label:
                continue
            full_url = f"https://www.1mg.com{url_path}" if url_path.startswith("/") else url_path
            if "/drugs/" in url_path:
                candidates.append({"name": clean_label, "url": full_url, "type": "drug"})
            elif "/generics/" in url_path:
                candidates.append({"name": clean_label, "url": full_url, "type": "generic"})
            elif "/search/all" in url_path:
                query_suggestions.append(clean_label)
        return candidates, query_suggestions

    def _rank_candidates(self, candidates: list[dict], query: str) -> list[dict]:
        """Rank /drugs/ and /generics/ candidates against the user's drug query."""
        q_lower = query.lower().strip()
        q_tokens = [t for t in re.findall(r"[a-z0-9]+", q_lower) if t not in self.UNIT_TOKENS]
        has_strength = bool(self._extract_requested_strength(query))

        def score(item: dict) -> tuple:
            name_low = item["name"].lower()
            base_name = name_low.split(" in drugs")[0].split(" in ")[0].strip()
            base_norm = re.sub(r"[^a-z0-9]+", " ", base_name).strip()
            q_norm = re.sub(r"[^a-z0-9]+", " ", q_lower).strip()
            name_tokens = set(base_norm.split())

            exact_generic = 1 if (item["type"] == "generic" and base_norm == q_norm and not has_strength) else 0
            exact_brand = 1 if (item["type"] == "drug" and base_norm.startswith(q_norm)) else 0
            token_hits = sum(1 for t in q_tokens if t in name_tokens or t in base_norm)
            is_drug = 1 if item["type"] == "drug" else 0
            # Prefer generics when exact generic salt name (no strength), otherwise prefer drugs for brand/strength queries
            type_pref = (1 if item["type"] == "generic" else 0) if (exact_generic or (not has_strength and any(c["type"] == "generic" and re.sub(r"[^a-z0-9]+", " ", c["name"].lower().split(" in ")[0]).strip() == q_norm for c in candidates))) else is_drug
            return (exact_generic, exact_brand, token_hits, type_pref, -len(base_name))

        ranked = sorted(candidates, key=score, reverse=True)
        seen = set()
        unique = []
        for d in ranked:
            key = re.sub(r"\s+", " ", d["name"].lower().split(" in ")[0]).strip()
            if key not in seen:
                seen.add(key)
                unique.append(d)
        return unique

    def search_1mg(self, query: str) -> Optional[list[dict]]:
        try:
            clean_query = query.strip()
            if not clean_query:
                return None

            raw_results = self._fetch_suggestions(clean_query)
            candidates, query_suggestions = self._collect_candidates_from_suggestions(raw_results)

            # Fallback 1: if suggestions only gave /search/all? links, scrape search/all and/or follow top suggestion
            if not candidates and query_suggestions:
                candidates.extend(self._scrape_search_all_links(clean_query))
                if not candidates:
                    for qs in query_suggestions[:2]:
                        if qs.lower() != clean_query.lower():
                            more_raw = self._fetch_suggestions(qs)
                            more_cands, _ = self._collect_candidates_from_suggestions(more_raw)
                            candidates.extend(more_cands)
                            if candidates:
                                break

            # Fallback 2: if exact strength query returned nothing, retry without strength (e.g., "Inderal 650" -> "Inderal")
            base_query = self._strip_strength(clean_query)
            if not candidates and base_query.lower() != clean_query.lower():
                base_raw = self._fetch_suggestions(base_query)
                base_cands, base_qs = self._collect_candidates_from_suggestions(base_raw)
                candidates.extend(base_cands)
                if not candidates and base_qs:
                    candidates.extend(self._scrape_search_all_links(base_query))

            if not candidates:
                candidates.extend(self._scrape_search_all_links(clean_query))

            if not candidates:
                return None

            ranked = self._rank_candidates(candidates, clean_query)
            return ranked[:3] if ranked else None
        except Exception:
            return None

    def _parse_drug_initial_state(self, state: dict) -> dict:
        """Extract structured drug sections from 1mg /drugs/ __INITIAL_STATE__."""
        result: dict = {}
        sd = (state.get("drugPageReducer") or {}).get("staticData")
        if not sd:
            return result

        sku = sd.get("sku") or {}
        page_title = (sd.get("pageTitleData") or {}).get("header", "")
        name = (sku.get("name") or page_title or "").strip()
        if name:
            result["name"] = name

        salt_html = ((sku.get("summary") or {}).get("salt_composition") or {}).get("display_text", "")
        comp_items = self._clean_html_fragment(salt_html)
        if comp_items:
            result["composition"] = ", ".join(comp_items)

        marketer = ((sku.get("marketer") or {}).get("name") or "").strip()
        manufacturer = ((sku.get("manufacturer") or {}).get("name") or "").strip()
        if marketer or manufacturer:
            result["manufacturer"] = marketer or manufacturer

        intro_html = ((sd.get("productIntroduction") or {}).get("content") or "") or (
            (sd.get("shortIntroduction") or {}).get("content") or ""
        )
        about_items = self._clean_html_fragment(intro_html)
        if about_items:
            result["about"] = about_items

        uses_html = (sd.get("productUses") or {}).get("content") or ""
        uses_items = self._clean_html_fragment(uses_html)
        if not uses_items:
            benefits_html = (sd.get("productBenefits") or {}).get("content") or ""
            uses_items = self._clean_html_fragment(benefits_html)
        if uses_items:
            result["uses"] = uses_items

        side_html = (sd.get("sideEffect") or {}).get("content") or ""
        side_items = self._clean_html_fragment(side_html)
        if side_items:
            result["side_effects"] = side_items

        how_use_html = (sd.get("howToUse") or {}).get("content") or ""
        how_use_items = self._clean_html_fragment(how_use_html)
        if how_use_items:
            result["how_to_use"] = how_use_items

        how_works_html = (sd.get("howWorks") or {}).get("content") or ""
        how_works_items = self._clean_html_fragment(how_works_html)
        if how_works_items:
            result["how_it_works"] = how_works_items

        warnings = (sd.get("safetyAdvice") or {}).get("warnings") or []
        safety_items = []
        for w in warnings:
            topic = (w.get("displayText") or "").strip()
            label = (w.get("label") or "").strip()
            desc = re.sub(r"\s+", " ", (w.get("description") or "")).strip()
            if topic and desc:
                prefix = f"{topic} ({label})" if label else topic
                safety_items.append(f"{prefix}: {desc}")
        if safety_items:
            result["safety_advice"] = safety_items

        tips_html = (sd.get("quickTips") or {}).get("content") or ""
        tips_items = self._clean_html_fragment(tips_html)
        if tips_items:
            result["expert_advice"] = tips_items

        return result

    def _parse_generic_initial_state(self, state: dict) -> dict:
        """Extract structured drug sections from 1mg /generics/ __INITIAL_STATE__."""
        result: dict = {}
        gdata = (state.get("genericSaltPageReducer") or {}).get("data")
        if not gdata:
            return result

        name = ((gdata.get("headerInfo") or {}).get("header") or "").strip()
        if name:
            result["name"] = name
            result["composition"] = name

        comp_val = ((gdata.get("composition") or {}).get("value") or {})
        uses_html = ((comp_val.get("uses") or {}).get("display_text") or "")
        uses_items = self._clean_html_fragment(uses_html)
        if uses_items:
            result["uses"] = uses_items

        mech_html = ((comp_val.get("mechanism_of_action") or {}).get("display_text") or "")
        mech_items = self._clean_html_fragment(mech_html)
        if mech_items:
            result["how_it_works"] = mech_items

        se_obj = comp_val.get("side_effects") or {}
        se_items = []
        if se_obj.get("text"):
            se_items.extend(self._clean_html_fragment(se_obj["text"]))
        for val in se_obj.get("values") or []:
            if isinstance(val, str) and val.strip():
                se_items.append(val.strip())
            elif isinstance(val, dict) and val.get("name"):
                se_items.append(str(val["name"]).strip())
        if se_items:
            result["side_effects"] = se_items

        ea_html = ((gdata.get("expertAdvice") or {}).get("displayText") or "") or (
            (comp_val.get("expert_advice") or {}).get("display_text") or ""
        )
        ea_items = self._clean_html_fragment(ea_html)
        if ea_items:
            result["expert_advice"] = ea_items

        return result

    def _map_heading_to_key(self, heading_text: str) -> Optional[str]:
        low = heading_text.lower().strip()
        for kw, mapped in self.SECTION_HEADING_MAP.items():
            if kw in low:
                return mapped
        return None

    def _parse_dom_fallback(self, soup: BeautifulSoup, result: dict) -> None:
        """Populate missing fields by inspecting modern /drugs/ and legacy /generics/ DOM."""
        if not result.get("name"):
            h1 = soup.find("h1")
            if h1:
                result["name"] = h1.get_text(" ", strip=True)

        # Extract Composition and Marketer details near H1 on /drugs/ pages
        if not result.get("composition") or not result.get("manufacturer"):
            for label_text, field_key in (("Composition", "composition"), ("Marketer details", "manufacturer")):
                if result.get(field_key):
                    continue
                label_el = soup.find("div", string=lambda s, lbl=label_text: s and lbl.lower() in s.lower())
                if label_el and label_el.parent:
                    sibs = [
                        re.sub(r"\s+", " ", c.get_text(" ", strip=True)).strip()
                        for c in label_el.parent.find_all(["div", "a"], recursive=False)
                        if c is not label_el
                    ]
                    val = " ".join(s for s in sibs if s).strip()
                    if val:
                        result[field_key] = val

        # Legacy /generics/ pTop-16 sections
        for section_div in soup.find_all("div", class_="pTop-16"):
            heading = section_div.find(["h2", "h3", "h4"])
            if not heading:
                continue
            key = self._map_heading_to_key(heading.get_text(" ", strip=True))
            if not key or result.get(key):
                continue
            content_divs = section_div.find_all("div", class_=lambda c: c and "bodyRegular" in c)
            texts = []
            for cd in content_divs:
                t = re.sub(r"\s+", " ", cd.get_text(" ", strip=True)).strip()
                if len(t) > 10:
                    texts.append(t)
            if texts:
                result[key] = texts

        # Modern /drugs/ & /generics/ h2 sections
        for h2 in soup.find_all("h2"):
            heading_text = h2.get_text(" ", strip=True)
            key = self._map_heading_to_key(heading_text)
            if not key or result.get(key):
                continue
            container = h2.parent
            while container and container.parent and len(container.get_text(" ", strip=True)) <= len(heading_text) + 5:
                container = container.parent
            if not container or len(container.find_all("h2")) > 1:
                continue
            if key == "about" and container.find(["h3", "h4"]):
                continue
            clone = BeautifulSoup(str(container), "html.parser")
            for h_tag in clone.find_all("h2"):
                h_tag.decompose()
            items = self._clean_html_fragment(str(clone))
            if items:
                result[key] = items

    def get_drug_details(self, drug_url: str) -> Optional[dict]:
        try:
            resp = self.client.get(drug_url, headers={**self.HEADERS, "Accept": "text/html"})
            if resp.status_code != 200:
                return None

            html = resp.text
            soup = BeautifulSoup(html, "html.parser")
            result: dict = {}

            state = self._extract_initial_state(html)
            if state:
                if "/generics/" in drug_url or (state.get("genericSaltPageReducer") or {}).get("data"):
                    result.update(self._parse_generic_initial_state(state))
                if (state.get("drugPageReducer") or {}).get("staticData"):
                    result.update(self._parse_drug_initial_state(state))

            self._parse_dom_fallback(soup, result)

            content_keys = (
                "about", "uses", "side_effects", "how_to_use",
                "how_it_works", "safety_advice", "expert_advice",
            )
            if not any(result.get(k) for k in content_keys):
                return None

            return result
        except Exception:
            return None

    def _build_strength_note(self, drug_name: str, items_with_details: list[dict]) -> Optional[str]:
        requested = self._extract_requested_strength(drug_name)
        if not requested or not items_with_details:
            return None
        if any(self._matches_requested_strength(d, requested) for d in items_with_details):
            return None
        return (
            f"Note: Exact strength '{requested}' for '{drug_name}' was not found on 1mg; "
            "showing closest official 1mg listing(s)."
        )

    @staticmethod
    def _truncate_text(text: str, max_chars: int = 1200) -> str:
        if len(text) <= max_chars:
            return text
        clipped = text[: max_chars - 3].rsplit(" ", 1)[0].rstrip(" ,;:|")
        return f"{clipped}..."

    def scrape_medical_info(self, query: str) -> str:
        all_info = []
        drug_name = self._extract_drug_name(query)
        search_results = self.search_1mg(drug_name)
        if search_results:
            fetched = []
            for result in search_results[:2]:
                details = self.get_drug_details(result["url"])
                if details:
                    fetched.append((result, details))

            strength_note = self._build_strength_note(drug_name, [d for _, d in fetched])
            if strength_note:
                all_info.append(strength_note)

            for result, details in fetched:
                drug_url = result.get("url", "")
                lines = [f"Source: 1mg | Drug: {details.get('name', result['name'])}"]
                if drug_url:
                    lines.append(f"URL: {drug_url}")
                if details.get("composition"):
                    lines.append(f"Composition: {details['composition']}")
                if details.get("manufacturer"):
                    lines.append(f"Manufacturer: {details['manufacturer']}")
                if details.get("about"):
                    lines.append("Information: " + " ".join(details["about"][:2]))
                if details.get("uses"):
                    lines.append("\nUses:\n" + "\n".join(f"- {u}" for u in details["uses"]))
                if details.get("side_effects"):
                    lines.append("\nSide Effects:\n" + "\n".join(f"- {s}" for s in details["side_effects"]))
                if details.get("how_to_use"):
                    lines.append("\nHow to Use:\n" + "\n".join(f"- {h}" for h in details["how_to_use"]))
                if details.get("how_it_works"):
                    lines.append("\nHow It Works:\n" + "\n".join(f"- {w}" for w in details["how_it_works"]))
                if details.get("safety_advice"):
                    lines.append("\nSafety Advice:\n" + "\n".join(f"- {s}" for s in details["safety_advice"]))
                if details.get("expert_advice"):
                    lines.append("\nExpert Advice / Quick Tips:\n" + "\n".join(f"- {a}" for a in details["expert_advice"]))

                details_text = "\n".join(lines)
                details_text = re.sub(r"(?m)^[\s]*[-*_]{3,}[\s]*$", "", details_text)
                details_text = re.sub(r"\n{3,}", "\n\n", details_text)
                all_info.append(details_text)
        return "\n\n".join(all_info) if all_info else f"No drug information found for: {query}"

    def _extract_drug_name(self, query: str) -> str:
        tokens = re.findall(r"[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*", query.strip())
        if not tokens:
            return query.strip()

        filtered = [t for t in tokens if t.lower() not in self.CONVERSATIONAL_STOP_WORDS]
        if not filtered:
            return query.strip()

        # Strip generic dosage/intent words ONLY when another drug/brand word remains
        stripped = [t for t in filtered if t.lower() not in self.DOSAGE_AND_INTENT_WORDS]
        has_brand_word = any(
            re.search(r"[a-zA-Z]", t) and t.lower() not in self.UNIT_TOKENS
            for t in stripped
        )
        meaningful = stripped if has_brand_word else filtered
        return " ".join(meaningful)

    def get_structured_info(self, query: str) -> list[dict]:
        results = []
        drug_name = self._extract_drug_name(query)
        search = self.search_1mg(drug_name)
        if not search:
            return results

        fetched = []
        for item in search[:2]:
            details = self.get_drug_details(item["url"])
            if details:
                fetched.append((item, details))

        strength_note = self._build_strength_note(drug_name, [d for _, d in fetched])

        for idx, (item, details) in enumerate(fetched):
            parts = []
            if idx == 0 and strength_note:
                parts.append(strength_note)
            if details.get("composition"):
                parts.append(f"Composition: {details['composition']}")
            if details.get("manufacturer"):
                parts.append(f"Manufacturer: {details['manufacturer']}")
            if details.get("about"):
                parts.append("About: " + self._truncate_text(" ".join(details["about"]), 240))
            if details.get("uses"):
                parts.append("Uses: " + "; ".join(details["uses"][:6]))
            if details.get("side_effects"):
                se_items = [
                    s for s in details["side_effects"]
                    if not s.lower().startswith("most side effects do not require any medical attention")
                    and not s.lower().startswith("common side effects of ")
                ] or details["side_effects"]
                parts.append("Side Effects: " + "; ".join(se_items[:6]))
            if details.get("how_to_use"):
                parts.append("How to Use: " + self._truncate_text(" ".join(details["how_to_use"]), 220))
            if details.get("safety_advice"):
                parts.append("Safety Advice: " + "; ".join(details["safety_advice"][:3]))
            if details.get("expert_advice"):
                parts.append("Quick Tips: " + "; ".join(details["expert_advice"][:3]))

            content = self._truncate_text(" | ".join(parts), 1200)
            results.append({
                "title": f"1mg: {details.get('name', item['name'])}",
                "url": item["url"],
                "content": content,
                "relevance_score": 0.95 if idx == 0 else 0.9,
                "source": "1mg",
            })
        return results

    def close(self):
        self.client.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
