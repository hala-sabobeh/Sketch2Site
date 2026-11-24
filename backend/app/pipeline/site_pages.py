from __future__ import annotations

import re

from app.schemas import LayoutNode, PageStyle, SitePage

MAX_PAGES = 8
SHARED_TYPES = {"navbar", "footer", "sidebar"}
RESERVED_SLUGS = {"api", "sites", "assets", "static", "index"}
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")


ARABIC_PAGE_NAMES = {
    "الرئيسية": "home", "الصفحة الرئيسية": "home", "من نحن": "about", "عن": "about", "قصتنا": "about",
    "تواصل": "contact", "تواصل معنا": "contact", "اتصل بنا": "contact", "اتصل": "contact",
    "القائمة": "menu", "المنيو": "menu", "الخدمات": "services", "خدماتنا": "services",
    "المنتجات": "products", "منتجاتنا": "products", "المعرض": "gallery", "الصور": "gallery",
    "الأسعار": "prices", "الاسعار": "prices", "الحجز": "booking", "احجز": "booking", "المدونة": "blog",
    "الفريق": "team", "فريقنا": "team", "العروض": "offers", "الأسئلة الشائعة": "faq", "الأسئلة": "faq",
    "الطلب": "order", "اطلب": "order", "الموقع": "location", "موقعنا": "location", "التقييمات": "reviews",
    "عنا": "about", "معرض الصور": "gallery", "زورونا": "contact",
}
ARABIC_LETTERS = dict(zip(
    "ابتثجحخدذرزسشصضطظعغفقكلمنهويىةءأإآؤئ",
    ["a", "b", "t", "th", "j", "h", "kh", "d", "th", "r", "z", "s", "sh", "s", "d", "t", "z", "a", "gh", "f",
     "q", "k", "l", "m", "n", "h", "w", "y", "a", "a", "", "a", "i", "a", "o", "e"]))


HARAKAT_RE = re.compile("[ً-ْـ]")


def _ascii_slug(text: str) -> str:
    text = " ".join(HARAKAT_RE.sub("", text).split())
    known = ARABIC_PAGE_NAMES.get(text)
    if known:
        return known
    text = "".join(ARABIC_LETTERS.get(ch, ch) for ch in text.replace("ال", "al-", 1))
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")[:40].strip("-")


def page_for_link(page: PageStyle, text: str) -> SitePage | None:
    pages = active(page)
    key = _ascii_slug(text)
    if not pages or not key:
        return None
    if key == "home":
        return pages[0]
    for p in pages:
        names = {name for name in (p.slug, _ascii_slug(p.name)) if name}
        if key in names or any(name.startswith(key + "-") or key.startswith(name + "-") for name in names):
            return p
    return None


def clean_pages(raw: object) -> list[SitePage] | None:
    if not isinstance(raw, list):
        return None
    pages: list[SitePage] = []
    used: set[str] = set()
    for entry in raw[:MAX_PAGES]:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"].strip():
            continue
        name = " ".join(entry["name"].split())[:40]
        sections = [s for s in entry.get("sections") or [] if isinstance(s, str)][:60]
        if not pages:
            slug = ""
        else:
            wanted = entry.get("slug") if isinstance(entry.get("slug"), str) else name
            slug = _ascii_slug(wanted) or _ascii_slug(name) or f"page-{len(pages) + 1}"
            if slug in RESERVED_SLUGS:
                slug += "-page"
            base, n = slug, 2
            while slug in used:
                slug, n = f"{base}-{n}"[:40], n + 1
        used.add(slug)
        description = entry.get("description")
        description = " ".join(description.split())[:200] or None if isinstance(description, str) else None
        pages.append(SitePage(name=name, slug=slug, sections=sections, description=description))
    return pages if len(pages) > 1 else None


def active(page: PageStyle) -> list[SitePage]:
    return page.pages if page.pages and len(page.pages) > 1 else []


def find(page: PageStyle, wanted: object) -> SitePage | None:
    if not isinstance(wanted, str):
        return None
    key = wanted.strip().lower()
    return next((p for p in active(page) if key in {p.slug, p.name.lower(), _ascii_slug(p.name)}), None)


def page_href(slug: str) -> str:
    return slug or "./"


def assignment(tree: LayoutNode, page: PageStyle) -> dict[str, str]:
    pages = active(page)
    if not pages:
        return {}
    listed = {section: p.slug for p in pages for section in p.sections}
    owner: dict[str, str] = {}
    current = pages[0].slug
    for child in tree.children:
        if child.type in SHARED_TYPES:
            continue
        current = listed.get(child.id, current)
        owner[child.id] = current
    return owner


def page_tree(tree: LayoutNode, page: PageStyle, slug: str) -> LayoutNode:
    owner = assignment(tree, page)
    if not owner:
        return tree
    kept = [c for c in tree.children if c.type in SHARED_TYPES or owner.get(c.id) == slug]
    footers = [c for c in kept if c.type == "footer"]
    body = [c for c in kept if c.type != "footer"]
    return tree.model_copy(update={"children": body + footers})


def current_slug(page: PageStyle, wanted: str | None) -> str:
    pages = active(page)
    if not pages:
        return ""
    return wanted if any(p.slug == wanted for p in pages) else pages[0].slug


def listing(page: PageStyle) -> list[dict[str, str]]:
    return [{"slug": p.slug, "name": p.name} for p in active(page)]


def describe(tree: LayoutNode, page: PageStyle) -> str:
    pages = active(page)
    if not pages:
        return ""
    owner = assignment(tree, page)
    lines = []
    for p in pages:
        ids = [node_id for node_id, slug in owner.items() if slug == p.slug]
        lines.append(f"- {p.name} ({page_href(p.slug)}): {', '.join(ids) or 'no sections yet'}")
    return ("Site pages (the navbar and footer show on every page; any section not listed follows the page "
            "of the section before it):\n" + "\n".join(lines))
