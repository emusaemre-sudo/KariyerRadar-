import io
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

MEMURLAR_CATEGORIES = [
    ("https://ilan.memurlar.net/kategori/4b-ilanlari/?Expire=false", "civil", "4/B"),
    ("https://ilan.memurlar.net/kategori/mahalli-ilanlari/?Expire=false", "civil", "Mahalli"),
    ("https://ilan.memurlar.net/kategori/kpss-b-ilanlari/?Expire=false", "civil", "KPSS-B"),
    ("https://ilan.memurlar.net/kategori/akademik-ilanlar-devlet/?Expire=false", "university", "Devlet Üniv."),
    ("https://ilan.memurlar.net/kategori/akademik-ilanlar-vakif/?Expire=false", "university", "Vakıf Üniv."),
]

TURKISH_MONTHS = {
    "ocak": 1,
    "şubat": 2,
    "mart": 3,
    "nisan": 4,
    "mayıs": 5,
    "haziran": 6,
    "temmuz": 7,
    "ağustos": 8,
    "eylül": 9,
    "ekim": 10,
    "kasım": 11,
    "aralık": 12,
}

INST_STOPWORDS = {
    "t", "c", "tc", "ve", "ile", "ilan", "ilani", "ilanı", "alacak", "alimi", "alımı",
    "alim", "alım", "personel", "sozlesmeli", "sözleşmeli", "memur", "memuru",
    "zabita", "zabıta", "itfaiye", "eri", "vkhi", "ogretim", "öğretim", "uyesi",
    "üyesi", "elemani", "elemanı", "rektörlüğünden", "rektorlugunden", "başkanlığından",
    "baskanligindan", "bakanlığından", "bakanligindan", "müdürlüğünden", "mudurlugunden",
    "kurumundan", "belediyesi", "belediye", "üniversitesi", "universitesi",
    "genel", "meslek", "yüksekokulu", "yuksekokulu", "aralık", "kasım", "ekim",
}

_thread_local = threading.local()


def _get_session() -> requests.Session:
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update(HEADERS)
        _thread_local.session = session
    return session


def prepare_display_text(text: str) -> str:
    """Collapse PDF hyphenated line breaks and normalize whitespace while preserving casing."""
    if not text:
        return ""
    cleaned = text.replace("İ\u0307", "İ").replace("i\u0307", "i")
    cleaned = re.sub(r"-\s*\r?\n\s*", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def normalize_tr(text: str) -> str:
    """Normalize Turkish text for matching while keeping 1:1 index alignment with prepare_display_text."""
    if not text:
        return ""
    cleaned = prepare_display_text(text)
    norm = cleaned.replace("İ", "i").replace("I", "ı").lower().replace("\u0307", "")
    return norm


def _ascii_fold(text: str) -> str:
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return normalize_tr(text).translate(tr_map)


def _extract_snippet(display_text: str, start: int, end: int, pad_left: int = 45, pad_right: int = 75) -> str:
    left = max(0, start - pad_left)
    right = min(len(display_text), end + pad_right)
    snippet = display_text[left:right].strip()
    if left > 0:
        snippet = "..." + snippet
    if right < len(display_text):
        snippet = snippet + "..."
    return snippet


def _has_negative_window(norm_text: str, start: int, end: int) -> bool:
    window = norm_text[max(0, start - 50) : min(len(norm_text), end + 50)]
    return (
        ("mezun olmayıp" in window)
        or ("hariç" in window)
        or ("kayıtlı öğrenci" in window)
    )


def match_ilkogretim_matematik(text: str) -> tuple[bool, str, str]:
    """Check if text requires İlköğretim Matematik Öğretmenliği (or general Matematik Öğretmenliği)."""
    display = prepare_display_text(text)
    norm = normalize_tr(display)

    m = re.search(r"ilköğretim\s+matematik(?:\s+(?:öğretmenliğ\w*|eğitim\w*))?", norm)
    if m and not _has_negative_window(norm, m.start(), m.end()):
        return True, "İlköğretim Matematik Öğretmenliği", _extract_snippet(display, m.start(), m.end())

    m2 = re.search(r"(?<!ortaöğretim\s)(?<!lise\s)\bmatematik\s+öğretmenliğ\w*", norm)
    if m2 and not _has_negative_window(norm, m2.start(), m2.end()):
        return True, "Matematik Öğretmenliği", _extract_snippet(display, m2.start(), m2.end())

    return False, "", ""


_ANY_BACHELOR_PATTERNS = [
    (
        "Herhangi bir lisans mezunu",
        re.compile(
            r"herhangi\s+bir\s+(?:(?:en\s+az\s+)?(?:4|dört)\s+yıllık\s+)?"
            r"(?:yükseköğretim\s+kurum\w*\s+)?lisans"
            r"(?:\s+(?:program\w*|bölüm\w*|düzey\w*|mezun\w*|eğitim\w*))?"
        ),
    ),
    (
        "Herhangi bir 4 yıllık fakülte/yüksekokul mezunu",
        re.compile(
            r"(?:en\s+az\s+)?(?:4|dört)\s+yıllık\s+(?:eğitim\s+veren\s+)?"
            r"(?:fakülte\w*|yüksekokul\w*|yükseköğretim\s+kurum\w*)[^.]{0,50}"
            r"herhangi\s+birinden\s+mezun"
        ),
    ),
    (
        "Herhangi bir lisans programından mezun",
        re.compile(
            r"(?:yükseköğretim\s+kurum\w*|üniversitelerin|(?:en\s+az\s+)?(?:4|dört)\s+yıllık)\s+"
            r"(?<!yüksek\s)lisans\s+(?:düzeyinde\s+eğitim\s+veren\s+)?"
            r"(?:programların\w*|bölümlerin\w*|fakültelerin\w*)\s+herhangi\s+birinden\s+mezun"
        ),
    ),
    (
        "Tüm lisans programları",
        re.compile(r"(?:tüm|bütün)\s+lisans\s+(?:program\w*|bölüm\w*|mezun\w*)"),
    ),
    (
        "Bölüm şartı aranmaksızın lisans",
        re.compile(
            r"(?:bölüm|alan|program)\s+şartı\s+(?:aranmaksızın|olmaksızın|aranmadan)"
            r"[^.]{0,60}(?<!yüksek\s)lisans"
        ),
    ),
    (
        "Bölüm şartı aranmaksızın lisans",
        re.compile(
            r"(?<!yüksek\s)lisans[^.]{0,60}"
            r"(?:bölüm|alan|program)\s+şartı\s+(?:aranmaksızın|olmaksızın|aranmadan)"
        ),
    ),
]

_4001_PATTERN = re.compile(r"(?<!sayılı\s)\b4001\b(?!\s+sayılı)")
_EN_AZ_LISANS_PATTERN = re.compile(r"en\s+az\s+lisans\s+(?:düzeyinde\s+)?mezun\s+olmak")
_RESTRICTIVE_CONTEXT_WORDS = (
    "tabloda",
    "belirtilen",
    "yukarıdaki",
    "ilgili",
    "bölüm",
    "fakülte",
    "alanında",
    "tecrübe",
)


def match_any_bachelor(text: str) -> tuple[bool, str, str]:
    """Check if text accepts any bachelor's degree (4001 / herhangi bir lisans mezunu)."""
    display = prepare_display_text(text)
    norm = normalize_tr(display)

    for reason, pattern in _ANY_BACHELOR_PATTERNS:
        for m in pattern.finditer(norm):
            prefix = norm[max(0, m.start() - 12) : m.start()]
            if prefix.rstrip().endswith("yüksek"):
                continue
            if _has_negative_window(norm, m.start(), m.end()):
                continue
            return True, reason, _extract_snippet(display, m.start(), m.end())

    if any(kw in norm for kw in ("nitelik", "kpss", "lisans", "kadro", "kod")):
        for m in _4001_PATTERN.finditer(norm):
            if not _has_negative_window(norm, m.start(), m.end()):
                return True, "Herhangi bir lisans mezunu (4001)", _extract_snippet(display, m.start(), m.end())

    for m in _EN_AZ_LISANS_PATTERN.finditer(norm):
        if _has_negative_window(norm, m.start(), m.end()):
            continue
        ctx = norm[max(0, m.start() - 60) : min(len(norm), m.end() + 60)]
        if any(rw in ctx for rw in _RESTRICTIVE_CONTEXT_WORDS):
            continue
        return True, "En az lisans mezunu (genel)", _extract_snippet(display, m.start(), m.end())

    return False, "", ""


def classify_civil_ad(
    title: str,
    text: str,
    has_image_table: bool = False,
    checked_pdf: bool = False,
) -> dict:
    """Classify a civil-service / 4B ad as suitable or unsuitable for the user."""
    combined = f"{title}\n{text}"
    ok, reason, snippet = match_ilkogretim_matematik(combined)
    if not ok:
        ok, reason, snippet = match_any_bachelor(combined)

    needs_manual = (not ok) and has_image_table and (not checked_pdf)
    return {
        "suitable": ok,
        "match_reason": reason,
        "match_snippet": snippet,
        "needs_manual_check": needs_manual,
    }


_NON_FACULTY_REGULATION = re.compile(r"öğretim\s+üyesi\s+dışındaki")
_ROLE_EXCLUDED_RE = re.compile(
    r"profesör|prof\.?\s*dr\.?|doçent|doç\.?\s*dr\.?|"
    r"doktor\s+öğretim\s+üyesi|dr\.?\s*öğr\.?\s*üyesi|"
    r"doçent\s+[uü]nvan\w*|doktora\s+(?:[uü]nvan\w*|derece\w*)"
)
_ROLE_ARS_RE = re.compile(r"araştırma\s+görevli\w*|arş\.?\s*gör\.?")
_ROLE_OGR_RE = re.compile(r"öğretim\s+görevli\w*|öğr\.?\s*gör\.?")
_SECTION_MARKER_RE = re.compile(
    r"(?P<ars>araştırma\s+görevli\w*|arş\.?\s*gör\.?)|"
    r"(?P<ogr>öğretim\s+görevli\w*|öğr\.?\s*gör\.?)|"
    r"(?P<excl>profesör|prof\.?\s*dr\.?|doçent|doç\.?\s*dr\.?|"
    r"doktor\s+öğretim\s+üyesi|dr\.?\s*öğr\.?\s*üyesi|"
    r"öğretim\s+üyesi(?!\s+dışındaki))"
)

_ROW_PREV_END_RE = re.compile(
    r"tel\s*:[^a-zA-Z0-9]{0,3}[\d\s()/-]{6,}|"
    r"https?://\S+|www\.\S+|"
    r"çeşitli\s+ilanlar?\s*\d*|"
    r"\d{2}\.\d{2}\.\d{4}\s+“[a-zçğıöşü]+”[^.]{0,60}“çeşitli\s+ilanlar”\s*\d*"
)
_ROW_CURR_START_RE = re.compile(
    r"\b20\d{2}/[a-z0-9-]+|"
    r"ilan\s+no\s*:?|"
    r"araştırma\s+görevli\w*|öğretim\s+görevli\w*|"
    r"arş\.?\s*gör\.?|öğr\.?\s*gör\.?"
)
_ROW_NEXT_BOUNDARY_RE = re.compile(
    r"tel\s*:|https?://|www\.|"
    r"\b20\d{2}/[a-z0-9-]+|"
    r"\d{2}\.\d{2}\.\d{4}\s+“|"
    r"profesör|doçent|doktor\s+öğretim\s+üyesi|dr\.?\s*öğr\.?\s*üyesi"
)

_BACHELOR_TRIGGER_RE = re.compile(
    r"(?<!yüksek\s)\blisans\s+(?:mezun\w*|program\w*|bölüm\w*|derece\w*|eğitim\w*)|"
    r"(?<!yüksek\s)\blisans\s+ve\s+(?:tezli\s+)?(?:yüksek\s+lisans|lisansüstü)|"
    r"(?:bölüm\w*|program\w*|fakülte\w*)\s+(?:herhangi\s+birinden\s+|birinden\s+)?mezun\w*\s+olmak|"
    r"(?<!yüksek\s)lisans(?:\s+veya\s+lisansüstü)?\s+mezunu\s+olmak"
)
_GRAD_TRIGGER_RE = re.compile(r"\b(?:tezli\s+)?yüksek\s+lisans\b|\bdoktora\b|\blisansüstü\b")
_GRAD_MATH_RE = re.compile(
    r"ilköğretim\s+matematik|"
    r"matematik\s+eğitimi|"
    r"\bmatematik\b(?!\s+mühendisliğ|\s+ve\s+bilgisayar|\s+ve\s+fen\s+bilimleri\s+eğitimi)"
)
_GRAD_BACKREF_RE = re.compile(
    r"\b(?:bu|ilgili|aynı)\s+alan(?:da|larda|lardan\s+birinde|ına|ında)?\b"
)
_ACADEMIC_CANDIDATE_RE = re.compile(
    r"ilköğretim\s+matematik|\bmatematik\b(?!\s+mühendisliğ|\s+ve\s+bilgisayar)"
)


def _detect_role_at(norm_text: str, pos: int) -> str | None:
    """Determine whether position `pos` belongs to Araştırma Görevlisi, Öğretim Görevlisi, or excluded faculty."""
    win_start = max(0, pos - 260)
    win_end = min(len(norm_text), pos + 160)
    window = norm_text[win_start:win_end]
    rel_pos = pos - win_start

    # Immediate kadro-row role markers
    local_markers: list[tuple[int, int, str | None]] = []
    for regex, role_val in (
        (_ROLE_EXCLUDED_RE, None),
        (_ROLE_ARS_RE, "Araştırma Görevlisi"),
        (_ROLE_OGR_RE, "Öğretim Görevlisi"),
    ):
        for m in regex.finditer(window):
            local_markers.append((m.start(), m.end(), role_val))

    before_local = [mk for mk in local_markers if mk[1] <= rel_pos + 15]
    if before_local:
        # Closest marker ending at/before pos
        return max(before_local, key=lambda mk: mk[1])[2]

    after_local = [mk for mk in local_markers if mk[0] > rel_pos and mk[0] <= rel_pos + 120]
    if after_local:
        return min(after_local, key=lambda mk: mk[0])[2]

    # Fall back to the most recent section heading marker anywhere before `pos`
    last_section: str | None = None
    for m in _SECTION_MARKER_RE.finditer(norm_text, 0, pos):
        if m.lastgroup == "ars":
            last_section = "Araştırma Görevlisi"
        elif m.lastgroup == "ogr":
            last_section = "Öğretim Görevlisi"
        else:
            last_section = None
    return last_section


def _extract_kadro_row(norm_text: str, start: int, end: int) -> tuple[int, int]:
    """Isolate a single kadro row around (start, end) to avoid adjacent-row bleed."""
    search_left = max(0, start - 340)
    left_slice = norm_text[search_left:start]

    row_start = search_left
    for m in _ROW_PREV_END_RE.finditer(left_slice):
        row_start = max(row_start, search_left + m.end())
    for m in _ROW_CURR_START_RE.finditer(left_slice):
        row_start = max(row_start, search_left + m.start())

    search_right = min(len(norm_text), end + 300)
    right_slice = norm_text[end:search_right]
    row_end = search_right
    m_next = _ROW_NEXT_BOUNDARY_RE.search(right_slice)
    if m_next:
        row_end = end + m_next.start()

    # Also stop before trailing Arş. Gör. / Öğr. Gör. belonging to the NEXT row (far after match)
    m_next_role = re.search(r"(?:araştırma\s+görevli|öğretim\s+görevli)", right_slice[120:])
    if m_next_role:
        row_end = min(row_end, end + 120 + m_next_role.start())

    return row_start, row_end


def _evaluate_academic_row(row_norm: str) -> tuple[bool, str]:
    """Evaluate bachelor and graduate degree requirements within one isolated academic kadro row."""
    clauses = [
        c.strip()
        for c in re.split(r"[.;]+|\bolup\b|,(?=\s*(?:[^,]{0,70}(?:yüksek\s+lisans|doktora|lisansüstü)))", row_norm)
        if c and c.strip()
    ]
    if not clauses:
        clauses = [row_norm]

    bachelor_clauses = []
    grad_clauses = []
    for cl in clauses:
        has_grad_cl = bool(_GRAD_TRIGGER_RE.search(cl))
        # Strip "yüksek lisans" temporarily to detect true bachelor triggers cleanly
        cl_no_yl = re.sub(r"\b(?:tezli\s+)?yüksek\s+lisans\b", "", cl)
        has_bach_cl = bool(_BACHELOR_TRIGGER_RE.search(cl_no_yl))

        if has_bach_cl:
            bachelor_clauses.append(cl)
        if has_grad_cl:
            grad_clauses.append(cl)

    has_bachelor_req = len(bachelor_clauses) > 0
    has_grad_req = len(grad_clauses) > 0

    bachelor_ok = False
    if has_bachelor_req:
        bachelor_text = " . ".join(bachelor_clauses)
        bachelor_ok = match_ilkogretim_matematik(bachelor_text)[0] or match_any_bachelor(bachelor_text)[0]

    grad_math_ok = False
    if has_grad_req:
        grad_text = " . ".join(grad_clauses)
        for m in _GRAD_MATH_RE.finditer(grad_text):
            if not _has_negative_window(grad_text, m.start(), m.end()):
                grad_math_ok = True
                break
        if not grad_math_ok and has_bachelor_req and bachelor_ok:
            if _GRAD_BACKREF_RE.search(grad_text):
                grad_math_ok = True

    if has_bachelor_req:
        if not bachelor_ok:
            return False, ""
        if has_grad_req:
            if not grad_math_ok:
                return False, ""
            return True, "İMÖ Lisans + Matematik YL/Doktora"
        return True, "İlköğretim Matematik Öğretmenliği"

    if has_grad_req and grad_math_ok:
        return True, "Matematik YL/Doktora (Lisans şartsız)"

    return False, ""


def classify_university_ad(title: str, text: str) -> dict:
    """Classify a university/academic ad strictly for Arş. Gör. / Öğr. Gör. with math eligibility."""
    combined = f"{title}\n{text}"
    display = prepare_display_text(combined)
    norm = normalize_tr(display)

    if not (_ROLE_ARS_RE.search(norm) or _ROLE_OGR_RE.search(norm)):
        return {"suitable": False, "role": "", "match_reason": "", "match_snippet": ""}

    for m in _ACADEMIC_CANDIDATE_RE.finditer(norm):
        if _has_negative_window(norm, m.start(), m.end()):
            continue
        role = _detect_role_at(norm, m.start())
        if role is None:
            continue
        row_start, row_end = _extract_kadro_row(norm, m.start(), m.end())
        ok, detail_reason = _evaluate_academic_row(norm[row_start:row_end])
        if ok:
            return {
                "suitable": True,
                "role": role,
                "match_reason": f"{role} • {detail_reason}",
                "match_snippet": _extract_snippet(display, row_start, row_end, pad_left=0, pad_right=0),
            }

    return {"suitable": False, "role": "", "match_reason": "", "match_snippet": ""}


def _clean_memurlar_title(raw_title: str) -> str:
    txt = " ".join(raw_title.split())
    txt = re.sub(r"^\d{2}:\d{2}\s+", "", txt)
    txt = re.sub(r"^\d{1,2}\s+[A-Za-zÇĞİÖŞÜçğıöşü]+\s+", "", txt)
    return txt.strip()


def _parse_tr_date(date_str: str) -> datetime | None:
    if not date_str:
        return None
    m = re.search(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(\d{4})", date_str)
    if not m:
        return None
    day = int(m.group(1))
    month_name = normalize_tr(m.group(2))
    year = int(m.group(3))
    month = TURKISH_MONTHS.get(month_name)
    if not month:
        return None
    try:
        return datetime(year, month, day)
    except ValueError:
        return None


def _extract_inst_tokens(text: str) -> set[str]:
    folded = _ascii_fold(text)
    tokens = re.findall(r"[a-z]{3,}", folded)
    return {t for t in tokens if t not in INST_STOPWORDS}


def _discover_latest_rg_date() -> datetime:
    session = _get_session()
    try:
        resp = session.get("https://www.resmigazete.gov.tr/", timeout=15)
        if resp.status_code == 200:
            m = re.search(r"(\d{8})-4\.htm", resp.text)
            if m:
                return datetime.strptime(m.group(1), "%Y%m%d")
    except Exception:
        pass
    return datetime.now()


def _fetch_rg_day_index(day_dt: datetime) -> list[dict]:
    session = _get_session()
    y = day_dt.strftime("%Y")
    m = day_dt.strftime("%m")
    ymd = day_dt.strftime("%Y%m%d")
    index_url = f"https://www.resmigazete.gov.tr/ilanlar/eskiilanlar/{y}/{m}/{ymd}-4.htm"
    items = []
    try:
        resp = session.get(index_url, timeout=12)
        if resp.status_code != 200:
            return []
        resp.encoding = resp.apparent_encoding or "windows-1254"
        soup = BeautifulSoup(resp.text, "html.parser")
        seen = set()
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href.lower().endswith(".pdf"):
                continue
            pdf_url = urljoin(index_url, href)
            if pdf_url in seen:
                continue
            seen.add(pdf_url)
            title = " ".join(a.get_text(" ").split()).rstrip(":")
            if not title:
                continue
            items.append(
                {
                    "date": day_dt,
                    "title": title,
                    "pdf_url": pdf_url,
                    "tokens": _extract_inst_tokens(title),
                }
            )
    except Exception:
        return []
    return items


def build_rg_index(days: int = 14) -> tuple[datetime, list[dict]]:
    """Fetch Resmî Gazete Çeşitli İlanlar index entries for the last N days."""
    latest_dt = _discover_latest_rg_date()
    dates = [latest_dt - timedelta(days=offset) for offset in range(days)]
    all_entries: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for day_entries in ex.map(_fetch_rg_day_index, dates):
            all_entries.extend(day_entries)
    return latest_dt, all_entries


class PdfCache:
    """Thread-safe in-memory PDF text extractor cache for a single scan."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, str] = {}

    def get_text(self, pdf_url: str) -> str:
        with self._lock:
            if pdf_url in self._cache:
                return self._cache[pdf_url]

        text = ""
        try:
            resp = _get_session().get(pdf_url, timeout=18)
            if resp.status_code == 200 and resp.content.startswith(b"%PDF"):
                reader = PdfReader(io.BytesIO(resp.content))
                pages_txt = [page.extract_text() or "" for page in reader.pages]
                text = "\n".join(pages_txt)
        except Exception:
            text = ""

        with self._lock:
            self._cache[pdf_url] = text
        return text

    def count(self) -> int:
        with self._lock:
            return len(self._cache)


def _fetch_memurlar_category(url: str, kind: str, label: str) -> list[dict]:
    items = []
    try:
        resp = _get_session().get(url, timeout=15)
        if resp.status_code != 200:
            return []
        resp.encoding = "windows-1254"
        soup = BeautifulSoup(resp.text, "html.parser")
        container = soup.find("div", class_="content-items") or soup
        seen = set()
        for a in container.find_all("a", href=True):
            href = a["href"].strip()
            if not href.startswith("/ilan/") or href in seen:
                continue
            title = _clean_memurlar_title(a.get_text(" "))
            if len(title) < 10:
                continue
            seen.add(href)
            full_link = urljoin("https://ilan.memurlar.net", href)
            items.append(
                {
                    "title": title,
                    "link": full_link,
                    "kind": kind,
                    "categories": [label],
                }
            )
    except Exception:
        return []
    return items


def _fetch_memurlar_detail(item: dict) -> dict:
    title = item["title"]
    url = item["link"]
    detail_text = ""
    deadline = ""
    publish_date = None
    has_image_table = False

    try:
        resp = _get_session().get(url, timeout=15)
        if resp.status_code == 200:
            resp.encoding = "windows-1254"
            soup = BeautifulSoup(resp.text, "html.parser")
            art = soup.find("article")
            if art:
                art_txt = " ".join(art.get_text(" ").split())
                m_dl = re.search(
                    r"Son başvuru tarihi\s*:?\s*(\d{1,2}\s+[A-Za-zÇĞİÖŞÜçğıöşü]+\s+\d{4})",
                    art_txt,
                    re.I,
                )
                if m_dl:
                    deadline = m_dl.group(1)
                m_pub = re.search(
                    r"İlan Giriş\s*:?\s*(\d{1,2}\s+[A-Za-zÇĞİÖŞÜçğıöşü]+\s+\d{4})",
                    art_txt,
                    re.I,
                )
                if m_pub:
                    publish_date = _parse_tr_date(m_pub.group(1))

            det = soup.find("div", class_="detail")
            if det:
                imgs = [
                    img.get("src", "")
                    for img in det.find_all("img")
                    if "/advert/documents/" in img.get("src", "")
                ]
                has_image_table = len(imgs) > 0
                detail_text = det.get_text(" ")
    except Exception:
        pass

    return {
        **item,
        "detail_text": detail_text,
        "deadline": deadline,
        "publish_date": publish_date,
        "has_image_table": has_image_table,
    }


def _find_matching_rg_entry(item: dict, rg_entries: list[dict]) -> dict | None:
    """Match a Memurlar.net listing to its corresponding Resmî Gazete Çeşitli İlanlar PDF."""
    item_tokens = _extract_inst_tokens(item["title"])
    if not item_tokens:
        return None

    pub_date = item.get("publish_date")
    is_uni = item["kind"] == "university"

    best_entry = None
    best_score = 0.0

    for entry in rg_entries:
        entry_tokens = entry["tokens"]
        if not entry_tokens:
            continue
        if pub_date is not None:
            day_diff = abs((entry["date"] - pub_date).days)
            if day_diff > 3:
                continue
        else:
            day_diff = 1

        overlap = item_tokens & entry_tokens
        if not overlap:
            continue

        # Require meaningful institution overlap (e.g. university/city/ministry name)
        min_needed = 1 if len(entry_tokens) <= 2 else 2
        if len(overlap) < min_needed:
            continue

        entry_norm = normalize_tr(entry["title"])
        entry_is_uni = any(w in entry_norm for w in ("üniversite", "yüksekokul", "enstitü"))
        if is_uni and not entry_is_uni:
            continue

        score = (len(overlap) * 10.0) - day_diff
        if score > best_score:
            best_score = score
            best_entry = entry

    return best_entry


def _is_rg_recruitment_candidate(entry: dict) -> bool:
    norm = normalize_tr(entry["title"])
    has_org = any(
        w in norm
        for w in (
            "üniversite",
            "rektörlüğ",
            "yüksekokul",
            "bakanlığ",
            "belediye",
            "kurum",
            "başkanlığ",
            "müdürlüğ",
            "komutanlığ",
            "valiliğ",
            "enstitü",
        )
    )
    if not has_org:
        return False
    skip = ("mahkeme", "icra", "ihale", "satış", "tebligat", "sicil", "kayyım", "vakfı")
    return not any(s in norm for s in skip)


def _is_rg_job_pdf(pdf_text: str) -> bool:
    norm = normalize_tr(pdf_text[:3500])
    keywords = (
        "personel alım",
        "personel alınacak",
        "memur alım",
        "sözleşmeli personel",
        "kpss",
        "öğretim üyesi",
        "öğretim elemanı",
        "araştırma görevlisi",
        "öğretim görevlisi",
        "giriş sınavı",
        "zabıta memuru",
        "itfaiye eri",
        "kadro",
    )
    return any(k in norm for k in keywords)


def _is_rg_university_ad(title: str, pdf_text: str) -> bool:
    head = normalize_tr(f"{title} {pdf_text[:1200]}")
    academic_markers = (
        "öğretim üyesi",
        "öğretim elemanı",
        "araştırma görevlisi",
        "öğretim görevlisi",
        "doktor öğretim",
        "profesör",
        "doçent",
    )
    return any(m in head for m in academic_markers)


def _extract_rg_headline(entry_title: str, pdf_text: str) -> str:
    lines = [ln.strip() for ln in pdf_text.splitlines() if ln.strip()]
    for ln in lines[:12]:
        low = normalize_tr(ln)
        if any(w in low for w in ("ilanı", "ilani", "duyuru", "alınacak", "alımı", "alimi", "sınav")):
            if 10 <= len(ln) <= 130:
                return f"{entry_title} — {ln}"
    return entry_title


def classify_civil_subcategories(
    title: str,
    raw_categories: list[str],
    text: str = "",
) -> tuple[list[str], str]:
    """Return (subcategories, primary_group) for civil/4B/Mahalli ads."""
    subcategories: list[str] = []
    norm_title = normalize_tr(title)
    norm_head = normalize_tr(f"{title}\n{text[:1500]}")

    is_4b = "4/B" in raw_categories
    if not raw_categories:
        is_4b = bool(re.search(r"\b4\s*/\s*b\b|sözleşmeli\s+personel", norm_head))

    is_mahalli = ("Mahalli" in raw_categories) or any(
        kw in norm_title for kw in ("belediye", "il özel idaresi", "mahalli idare")
    )

    if is_4b:
        subcategories.append("4/B")
    if is_mahalli:
        subcategories.append("Mahalli")
    if not subcategories:
        subcategories.append("Diğer")

    if "Mahalli" in subcategories:
        primary_group = "Mahalli"
    elif "4/B" in subcategories:
        primary_group = "4/B"
    else:
        primary_group = "Diğer"

    return subcategories, primary_group


def _format_memurlar_categories(raw_categories: list[str]) -> str:
    cats = list(raw_categories)
    if "Mahalli" in cats and "KPSS-B" in cats:
        cats = [c for c in cats if c != "KPSS-B"]
    return ", ".join(cats)


def fetch_all_ads(progress_cb=None) -> dict:
    """Fetch, cross-check, and classify Memurlar.net (4/B, Mahalli, KPSS-B, Akademik) and Resmî Gazete ads."""

    def report(msg: str) -> None:
        if progress_cb:
            try:
                progress_cb(msg)
            except Exception:
                pass

    report("Memurlar.net ve Resmî Gazete listeleri alınıyor...")
    with ThreadPoolExecutor(max_workers=6) as ex:
        cat_futures = [
            ex.submit(_fetch_memurlar_category, url, kind, label)
            for url, kind, label in MEMURLAR_CATEGORIES
        ]
        rg_future = ex.submit(build_rg_index, 14)

        raw_memurlar = []
        for f in cat_futures:
            raw_memurlar.extend(f.result())
        latest_rg_dt, rg_entries = rg_future.result()

    # Deduplicate Memurlar.net listings by URL while preserving category tags
    merged_by_url: dict[str, dict] = {}
    for item in raw_memurlar:
        existing = merged_by_url.get(item["link"])
        if existing:
            for cat in item["categories"]:
                if cat not in existing["categories"]:
                    existing["categories"].append(cat)
        else:
            merged_by_url[item["link"]] = item

    memurlar_items = list(merged_by_url.values())

    report(f"{len(memurlar_items)} Memurlar.net ilanı detaylandırılıyor...")
    with ThreadPoolExecutor(max_workers=8) as ex:
        detailed_items = list(ex.map(_fetch_memurlar_detail, memurlar_items))

    pdf_cache = PdfCache()
    matched_rg_urls: set[str] = set()
    matched_rg_keys: set[tuple[str, str]] = set()

    # Cross-match Memurlar.net listings to Resmî Gazete PDFs when tables are embedded as images
    rg_match_tasks: list[tuple[dict, dict]] = []
    for item in detailed_items:
        if item["has_image_table"] or item["kind"] == "university":
            rg_entry = _find_matching_rg_entry(item, rg_entries)
            if rg_entry:
                rg_match_tasks.append((item, rg_entry))

    if rg_match_tasks:
        report(f"Eşleşen {len(rg_match_tasks)} Resmî Gazete PDF inceleniyor...")
        with ThreadPoolExecutor(max_workers=6) as ex:
            pdf_texts = list(ex.map(lambda pair: pdf_cache.get_text(pair[1]["pdf_url"]), rg_match_tasks))
        for (item, rg_entry), pdf_txt in zip(rg_match_tasks, pdf_texts):
            if pdf_txt:
                item["detail_text"] = f"{item['detail_text']}\n{pdf_txt}"
                item["checked_pdf"] = True
                item["rg_pdf_url"] = rg_entry["pdf_url"]
                matched_rg_urls.add(rg_entry["pdf_url"])
                matched_rg_keys.add(
                    (" ".join(sorted(rg_entry["tokens"])), rg_entry["date"].strftime("%Y%m%d"))
                )

    civil_suitable: list[dict] = []
    civil_unsuitable: list[dict] = []
    university_suitable: list[dict] = []
    total_university_scanned = 0

    for item in detailed_items:
        cat_label = _format_memurlar_categories(item["categories"])
        checked_pdf = bool(item.get("checked_pdf", False))
        source_text = f"Memurlar.net ({cat_label})"
        if checked_pdf:
            source_text += " + Resmî Gazete PDF"

        if item["kind"] == "civil":
            cls = classify_civil_ad(
                item["title"],
                item["detail_text"],
                has_image_table=item["has_image_table"],
                checked_pdf=checked_pdf,
            )
            subcategories, primary_group = classify_civil_subcategories(
                item["title"],
                item["categories"],
                item["detail_text"],
            )
            record = {
                "title": item["title"],
                "source": source_text,
                "link": item["link"],
                "rg_pdf_url": item.get("rg_pdf_url", ""),
                "deadline": item.get("deadline", ""),
                "category": primary_group,
                "subcategories": subcategories,
                "group": primary_group,
                "match_reason": cls["match_reason"],
                "match_snippet": cls["match_snippet"],
                "needs_manual_check": cls["needs_manual_check"],
            }
            if cls["suitable"]:
                civil_suitable.append(record)
            else:
                civil_unsuitable.append(record)
        else:
            total_university_scanned += 1
            cls = classify_university_ad(item["title"], item["detail_text"])
            if cls["suitable"]:
                role_tag = cls.get("role") or "Üniversite"
                university_suitable.append(
                    {
                        "title": item["title"],
                        "source": source_text,
                        "link": item["link"],
                        "rg_pdf_url": item.get("rg_pdf_url", ""),
                        "deadline": item.get("deadline", ""),
                        "category": "Üniversite",
                        "subcategories": [role_tag],
                        "group": "Üniversite",
                        "role": role_tag,
                        "match_reason": cls["match_reason"],
                        "match_snippet": cls["match_snippet"],
                        "needs_manual_check": False,
                    }
                )

    # Also scan recent 5 days of Resmî Gazete Çeşitli İlanlar PDFs directly (for ads not on Memurlar.net)
    recent_cutoff = latest_rg_dt - timedelta(days=4)
    standalone_candidates = [
        e
        for e in rg_entries
        if e["date"] >= recent_cutoff
        and e["pdf_url"] not in matched_rg_urls
        and (" ".join(sorted(e["tokens"])), e["date"].strftime("%Y%m%d")) not in matched_rg_keys
        and _is_rg_recruitment_candidate(e)
    ]

    if standalone_candidates:
        report(f"Son Resmî Gazete PDF'leri taranıyor ({len(standalone_candidates)} ilan)...")
        with ThreadPoolExecutor(max_workers=6) as ex:
            rg_texts = list(ex.map(lambda e: pdf_cache.get_text(e["pdf_url"]), standalone_candidates))

        for entry, pdf_txt in zip(standalone_candidates, rg_texts):
            if not pdf_txt or not _is_rg_job_pdf(pdf_txt):
                continue

            date_label = entry["date"].strftime("%d.%m.%Y")
            headline = _extract_rg_headline(entry["title"], pdf_txt)
            is_uni = _is_rg_university_ad(entry["title"], pdf_txt)

            if is_uni:
                total_university_scanned += 1
                cls = classify_university_ad(headline, pdf_txt)
                if cls["suitable"]:
                    role_tag = cls.get("role") or "Üniversite"
                    university_suitable.append(
                        {
                            "title": headline,
                            "source": f"Resmî Gazete ({date_label})",
                            "link": entry["pdf_url"],
                            "rg_pdf_url": entry["pdf_url"],
                            "deadline": "",
                            "category": "Üniversite",
                            "subcategories": [role_tag],
                            "group": "Üniversite",
                            "role": role_tag,
                            "match_reason": cls["match_reason"],
                            "match_snippet": cls["match_snippet"],
                            "needs_manual_check": False,
                        }
                    )
            else:
                cls = classify_civil_ad(
                    headline,
                    pdf_txt,
                    has_image_table=False,
                    checked_pdf=True,
                )
                subcategories, primary_group = classify_civil_subcategories(
                    headline,
                    [],
                    pdf_txt,
                )
                record = {
                    "title": headline,
                    "source": f"Resmî Gazete ({date_label})",
                    "link": entry["pdf_url"],
                    "rg_pdf_url": entry["pdf_url"],
                    "deadline": "",
                    "category": primary_group,
                    "subcategories": subcategories,
                    "group": primary_group,
                    "match_reason": cls["match_reason"],
                    "match_snippet": cls["match_snippet"],
                    "needs_manual_check": False,
                }
                if cls["suitable"]:
                    civil_suitable.append(record)
                else:
                    civil_unsuitable.append(record)

    return {
        "civil_suitable": civil_suitable,
        "civil_unsuitable": civil_unsuitable,
        "university_suitable": university_suitable,
        "stats": {
            "total_civil": len(civil_suitable) + len(civil_unsuitable),
            "total_university_scanned": total_university_scanned,
            "rg_pdfs_analyzed": pdf_cache.count(),
        },
    }
