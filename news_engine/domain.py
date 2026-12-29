from __future__ import annotations

import hashlib
import re
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Istanbul")
# Names that exist only here. 29 Dec 2026: "YÖK'ün 2026 Raporunda SDÜ'den Türkiye
# Birinciliği" was held as not local because the text says SDÜ, never Isparta.
LOCAL_NAMES = r'\bsdü\b|\bisubü\b|\bsüleyman demirel üniversite\w*|\bdavraz\b|\bisparta ?\d*spor\b'
PLACES = ('isparta', 'eğirdir', 'gelendost', 'keçiborlu', 'senirkent', 'sütçüler', 'şarkikaraağaç', 'uluborlu', 'yalvaç', 'yenişarbademli', 'atabey', 'aksu', 'gönen')
NEARBY_PLACES = ()
NEARBY_TOPICS = ("konser", "festival", "şenlik", "senlik", "tiyatro", "sinema", "sergi", "etkinlik", "atölye", "dans", "söyleşi", "kitap tanıtım", "turnuva", "koşu", "ulaşım", "ulasim", "eshot", "yol çalış", "yol calis", "yol kap", "kesinti", "fırtına", "firtina", "sağanak", "saganak", "sel uyar", "deprem", "yangın", "yangin", "tahliye", "kamu duyuru", "sağlık uyar", "saglik uyar", "hastane aç", "hastane kap", "acil sağlık hizmet", "acil saglik hizmet", "aile sağlığı merkez", "aile sagligi merkez")
CATEGORIES = {
    "news": "Yerel Haberler", "municipality": "Belediye", "concert": "Konserler",
    "festival": "Festivaller", "theatre": "Tiyatro", "cinema": "Sinema",
    "culture": "Kültür & Sanat", "event": "Etkinlikler", "family": "Aile & Çocuk",
    "sport": "Spor", "market": "Pazar & Fuar", "food": "Gastronomi",
    "tourism": "Turizm", "transport": "Ulaşım", "outage": "Kesintiler",
    "weather": "Hava Durumu", "education": "Eğitim", "health": "Sağlık",
    "public": "Kamu Duyuruları",
}
TERMS = {
    "concert": ("konser", "canlı müzik"), "festival": ("festival",),
    "theatre": ("tiyatro",), "cinema": ("sinema", "film göster"),
    "family": ("çocuk", "aile"), "sport": ("turnuva", "spor", "koşu"),
    "market": ("pazar", "fuar", "kermes"), "food": ("gastronomi", "mandalina", "zeytin"),
    "culture": ("sergi", "sanat", "atölye", "söyleşi", "dans", "kitap tanıtım"), "transport": ("eshot", "trafik", "yol çalış", "yol yenilen", "yol yenile", "yol bakım"),
    "outage": ("kesinti", "elektrik", "su kes"), "weather": ("meteoroloji", "fırtına", "yağış"),
    "education": ("kurs", "seminer", "eğitim"), "health": ("sağlık",),
    "tourism": ("turizm", "gezi"), "municipality": ("belediye",),
    "public": ("kaymakam", "afad"), "event": ("etkinlik", "şenlik"),
}
# 29 Dec 2026: none of 1,046 stored stories contained "bölüm", because "ölüm"
# matched inside it: every university department, hospital unit or road section
# was dropped unseen. "Böldü", "istifade" and "iddialı" hid the same way.
SENSITIVE = re.compile(r"cinayet|(?<!b)ölüm(?!süz)|(?<!b)öldü|vefat|\b(?:kaybettiklerimiz|cenaze\w*|defin\w*|taziye\w*|şehit\w*)\b|intihar|yaral[ıa]|suç|tutuk|gözaltı|tecavüz|istismar|yolsuz|rüşvet|dolandır|iddia(?!lı)|siyasi|seçim|partisi|mahkeme|şüpheli|itham|skandal|istifa(?!de)|kaçak|hırsız|ifşa|saldırı|göçmen|yakalan|uyuşturucu", re.I)

# 29 Dec 2026 review of both cities' real pages: words that carry a sensitive
# word without its meaning. "Hücre ölümü" is laboratory prose, "kuruyemiş seçimi"
# a choice at a shop, and "siyasi parti temsilcileri" a ceremony's guest list that
# had held all seven stories of Seferihisar's district governorate. Only these
# phrases, only in the text; a headline is always read whole.
HARMLESS = re.compile(
    r"\bhücre\s+ölüm\w*"
    r"|\b(?:ürün|meslek|alan|bölüm|tercih|kuruyemiş|g[ıi]da|malzeme|hediye|renk|tohum|fidan|kitap|okul|üniversite|kura"
    r"|k[ıi]yafet|doğru|yanl[ıi]ş)\s+seçim\w*|\bseçim\s+(?:işlem|yöntem|kriter|kuras)\w*", re.I)
# A play's plot or a singer's biography is fiction or history, not local news:
# "Suç ve Ceza" and "Romeo & Juliet" waited for a human as crime stories.
SHOW_CATEGORIES = ("theatre", "concert", "cinema")
TICKET_SELLERS = ("biletinial.com", "www.bubilet.com.tr", "etkinlik.io", "biletino.com", "www.biletix.com")


# One line of every official ceremony's guest list. It is dropped only from the
# text, and only where the text shows a ceremony's own guests or rites.
GUEST_LIST = re.compile(r"siyasi\s+part(?:i|iler)(?:nin|in)?\s+(?:[\w’'-]+\s+){0,3}?(?:temsilci|yönetici|başkan|mensup|üye)(?:ler|lar)\w*", re.I)
CEREMONY = re.compile(r"kaymakam|garnizon|daire\s+(?:amir|müdür)|muhtar|çelenk|şehit\s+aile", re.I)


def without_guest_list(text: str) -> str:
    return GUEST_LIST.sub(" ", text) if CEREMONY.search(text) else text


def ticketed_show(item: dict) -> bool:
    return (item.get("kind") == "event" and item.get("category") in SHOW_CATEGORIES
            and urlsplit(str(item.get("url") or "")).hostname in TICKET_SELLERS)


def sensitive(item: dict) -> bool:
    if ticketed_show(item):
        return False
    return bool(SENSITIVE.search(str(item.get("title") or "") + " " + HARMLESS.sub(" ", without_guest_list(str(item.get("description") or "")))))


def now() -> datetime:
    return datetime.now(TZ)


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)
    except (ValueError, TypeError, AttributeError):
        return None


def canonical(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith("utm_") and k not in ("fbclid", "gclid")]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/") or "/", urlencode(sorted(query)), ""))


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def normalized(value: str) -> str:
    return re.sub(r"\W+", " ", value.casefold().replace("\u0307", "").replace("ı", "i")).strip()


def local(text: str) -> bool:
    value = normalized(text)
    # Aksu/Gönen without Isparta evidence are ambiguous in other provinces.
    places = tuple(p for p in PLACES if p not in ('aksu', 'gönen'))
    return bool(re.search(LOCAL_NAMES, value)) or any(
        re.search(r'\b' + re.escape(normalized(p)) + r'\b', value) for p in places)


def category(text: str) -> str:
    text = text.casefold()
    return next((key for key, words in TERMS.items() if any(w in text for w in words)), 'news')
