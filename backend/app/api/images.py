from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from app.api.auth import require_owner
from app.config import settings
from app.limits import enforce

router = APIRouter(tags=["images"])

PUBLIC_PREFIX = "/api/public/images/"
FILE_NAME = re.compile(r"[0-9a-f]{32}\.(png|jpg|webp|gif)")
PROJECT_ID = re.compile(r"[\w-]{1,32}")
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}


def _extension(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    return None


ADDRESS = re.compile(r"/api/public/images/([\w-]{1,32})/([0-9a-f]{32}\.(png|jpg|webp|gif))")


def _attached_file(address: str) -> tuple[str, Path] | None:
    match = ADDRESS.fullmatch(address) if isinstance(address, str) else None
    if match is None:
        return None
    path = project_folder(match.group(1)) / match.group(2)
    return (match.group(1), path) if path.is_file() else None


def belongs_to(project_id: str, address: str) -> bool:
    found = _attached_file(address)
    return found is not None and found[0] == project_id


def image_data_url(address: str) -> str | None:
    found = _attached_file(address)
    if found is None or found[1].stat().st_size > settings.max_chat_image_bytes:
        return None
    media_type = MEDIA_TYPES[found[1].suffix.lstrip(".")]
    return f"data:{media_type};base64,{base64.b64encode(found[1].read_bytes()).decode('ascii')}"


def project_folder(project_id: str) -> Path:
    return settings.uploads_dir / project_id


def delete_project_images(project_id: str) -> None:
    shutil.rmtree(project_folder(project_id), ignore_errors=True)


def _store(project_id: str, data: bytes, extension: str) -> str:
    folder = project_folder(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{hashlib.sha256(data).hexdigest()[:32]}.{extension}"
    target = folder / name
    if not target.exists():
        if sum(1 for _ in folder.iterdir()) >= settings.max_images_per_project:
            raise HTTPException(409, "This site has reached its limit of uploaded photos.")
        target.write_bytes(data)
    return f"{PUBLIC_PREFIX}{project_id}/{name}"


@router.post("/api/projects/{project_id}/images", status_code=201, dependencies=[Depends(require_owner)])
async def upload_image(project_id: str, request: Request) -> dict:
    enforce(f"images:{project_id}", settings.images_per_hour, 3600, "Too many photos at once. Try again later.")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > settings.max_image_bytes:
            raise HTTPException(413, "This photo is too large.")
        chunks.append(chunk)
    data = b"".join(chunks)
    extension = _extension(data)
    if extension is None:
        raise HTTPException(415, "Choose a PNG, JPEG, WebP or GIF image.")
    return {"url": await asyncio.to_thread(_store, project_id, data, extension)}


@router.get(PUBLIC_PREFIX + "{project_id}/{name}")
def read_image(project_id: str, name: str) -> FileResponse:
    match = FILE_NAME.fullmatch(name)
    path = project_folder(project_id) / name
    if match is None or not PROJECT_ID.fullmatch(project_id) or not path.is_file():
        raise HTTPException(404, "image not found")
    return FileResponse(path, media_type=MEDIA_TYPES[match.group(1)], headers={
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cross-Origin-Resource-Policy": "cross-origin",
        "Cache-Control": "public, max-age=31536000, immutable",
    })


def image_file(address: str) -> Path | None:
    found = _attached_file(address)
    return found[1] if found else None
