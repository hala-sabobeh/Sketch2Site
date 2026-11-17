from __future__ import annotations

import re
from html import escape
import shutil
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.db.database import db_session
from app.db.models import PublishedSite, Version, _now
from app.pipeline import site_pages
from app.pipeline.compose import compose
from app.pipeline.layout_to_html import render_html
from app.pipeline.sanitize import sanitize_html
from app.pipeline.shapes_to_layout import shapes_to_layout
from app.schemas import Overlay, Shape

NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")
RESERVED = {"www", "api", "app", "admin", "localhost", "static", "assets", "ws", "mail"}


class PublishError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def validate_name(name: str) -> str:
    name = name.strip().lower()
    if not NAME_RE.match(name) or "--" in name:
        raise PublishError(422, "Use 1-40 characters: lowercase letters, numbers and single hyphens, "
                                "not starting or ending with a hyphen.")
    if name in RESERVED:
        raise PublishError(422, f'"{name}" is reserved, pick another name.')
    return name


def site_suffix() -> str:
    port = "" if settings.public_port in (80, 443) else f":{settings.public_port}"
    return f".{settings.public_host}{port}"


def site_url(name: str) -> str:
    return f"{settings.public_scheme}://{name}{site_suffix()}"


def site_dir(name: str) -> Path:
    return settings.sites_dir / name


def publish(project_id: str, name: str, version: Version) -> dict:
    name = validate_name(name)
    with db_session() as db:
        taken = db.scalars(select(PublishedSite).where(PublishedSite.name == name)).first()
        if taken is not None and taken.project_id != project_id:
            raise PublishError(409, f'"{name}" is already taken by another project.')

        old = db.scalars(select(PublishedSite).where(PublishedSite.project_id == project_id)).first()
        if old is not None and old.name != name:
            shutil.rmtree(site_dir(old.name), ignore_errors=True)
            db.delete(old)
            db.flush()

        out_dir = site_dir(name)
        out_dir.mkdir(parents=True, exist_ok=True)
        url = site_url(name)
        for old_page in out_dir.glob("*.html"):
            old_page.unlink()
        (out_dir / "index.html").write_text(_with_site_address(sanitize_html(version.html), url), encoding="utf-8")
        others = _other_pages(project_id, version)
        for slug, html in others.items():
            page_url = f"{url}/{slug}"
            (out_dir / f"{slug}.html").write_text(_with_site_address(sanitize_html(html), page_url), encoding="utf-8")
        _write_index_files(out_dir, url, list(others))

        site = taken or (old if old is not None and old.name == name else None)
        if site is None:
            site = PublishedSite(name=name, project_id=project_id, version_id=version.id, url=url)
            db.add(site)
        else:
            site.version_id = version.id
            site.url = url
            site.published_at = _now()
        db.flush()
        return {"name": name, "url": url, "version_id": version.id,
                "published_at": site.published_at.isoformat() if site.published_at else None}


def _other_pages(project_id: str, version: Version) -> dict[str, str]:
    data = version.data or {}
    user = Overlay(**data.get("user", {}))
    if not site_pages.active(user.page):
        return {}
    instant = shapes_to_layout([Shape(**s) for s in data.get("shapes", [])])
    tree, page = compose(instant, Overlay(**data.get("ai", {})), user)
    theme_id = data.get("theme_id")
    return {p.slug: render_html(tree, theme_id, page, project_id, p.slug)
            for p in site_pages.active(page) if p.slug}


SITE_FILES = {"sitemap.xml": "application/xml", "robots.txt": "text/plain"}


def _write_index_files(out_dir: Path, url: str, slugs: list[str]) -> None:
    addresses = [f"{url}/", *(f"{url}/{slug}" for slug in slugs)]
    entries = "".join(f"<url><loc>{escape(address)}</loc></url>" for address in addresses)
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</urlset>', encoding="utf-8")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {url}/sitemap.xml\n", encoding="utf-8")


def read_site_file(name: str, filename: str) -> tuple[str, str] | None:
    if not NAME_RE.match(name) or filename not in SITE_FILES:
        return None
    path = site_dir(name) / filename
    return (path.read_text(encoding="utf-8"), SITE_FILES[filename]) if path.is_file() else None


def _with_site_address(html: str, url: str) -> str:
    base = url.rstrip("/")
    html = html.replace('property="og:image" content="/api/', f'property="og:image" content="{base}/api/', 1)
    address = escape(base + "/", quote=True)
    return html.replace("</head>", f'<meta property="og:url" content="{address}"><link rel="canonical" href="{address}"></head>', 1)


def unpublish(project_id: str) -> bool:
    with db_session() as db:
        site = db.scalars(select(PublishedSite).where(PublishedSite.project_id == project_id)).first()
        if site is None:
            return False
        shutil.rmtree(site_dir(site.name), ignore_errors=True)
        db.delete(site)
        return True


def read_site(name: str, page: str = "") -> str | None:
    if not NAME_RE.match(name) or (page and not site_pages.SLUG_RE.match(page)):
        return None
    path = site_dir(name) / f"{page or 'index'}.html"
    return path.read_text(encoding="utf-8") if path.is_file() else None
