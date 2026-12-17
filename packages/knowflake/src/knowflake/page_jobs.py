"""Resumable publication of complete pages. The private open directory is the write barrier."""

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .common import (
    OPEN_PAGES, PAGE_FOLDERS, PAGE_JOBS, RESERVED, IncompleteBundleError, atomic_write_bytes,
    file_sha256, format_markdown_body, is_bundle, log_with_entry, markdown_link, parse_note,
    require_complete, safe_dir, vault_lock, write_lock,
)
from .index import rebuild_index
from .pages import _public_path, inspect_pages
from .write import page_header, page_markdown, stale_after_field


@dataclass(frozen=True)
class PageResult:
    job_id: str
    paths: list[str]


def _checked(vault: Path, pages: list[dict], expected: str) -> tuple[list[str], dict[str, str]]:
    preview, required = inspect_pages(vault, pages)
    if not preview.digest or preview.digest != expected:
        raise ValueError("invalid or outdated page preview; run pages preview again")
    return [p for p in preview.paths if p is not None], required


def _stage(vault: Path, pages: list[dict], paths: list[str], required: dict[str, str]) -> str:
    """Prepare all bytes privately before atomically making the job discoverable."""
    log = vault / "log.md"
    if log.is_symlink():
        raise ValueError("review the log symlink before creating pages")
    before = log.read_bytes() if log.exists() else None
    text = before.decode("utf-8") if before is not None else "# Update Log\n"
    day = dt.date.today().isoformat()
    titles = {vault / path: item["title"].strip() for path, item in zip(paths, pages)}
    parent = vault / PAGE_JOBS
    safe_dir(vault, parent)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        folder = Path(tmp)
        outputs = {}
        for i, (path, item) in enumerate(zip(paths, pages)):
            target = vault / path
            title = titles[target]
            links = []
            for rel in dict.fromkeys(item["related"]):
                other = vault / rel
                label = titles[other] if other in titles else parse_note(other, vault)["title"]
                links.append(markdown_link(target, other, label))
            fm = page_header(item["kind"], "draft", stale_after_field(item.get("stale_after", "")),
                             item.get("tags"), item.get("aliases"))
            body = format_markdown_body(item["body"], title)
            data = page_markdown(fm, title, body, links, []).encode("utf-8")
            atomic_write_bytes(folder / str(i), data)
            outputs[path] = hashlib.sha256(data).hexdigest()
            text = log_with_entry(text, "Wiki page", f"`{path}` created", day)
        data = text.encode("utf-8")
        atomic_write_bytes(folder / "log", data)
        if before is not None:
            os.chmod(folder / "log", log.stat().st_mode & 0o777)
        record = json.dumps({
            "outputs": outputs, "required": required,
            "old_log": hashlib.sha256(before).hexdigest() if before is not None else None,
            "new_log": hashlib.sha256(data).hexdigest(),
        }).encode()
        job_id = hashlib.sha256(record).hexdigest()
        atomic_write_bytes(folder / f"{job_id}.json", record)
        if (parent / job_id).exists():
            raise ValueError("this page job already completed")
        folder.rename(vault / OPEN_PAGES)
    return job_id


def _record(folder: Path, job_id: str) -> dict:
    file = folder / f"{job_id}.json"
    if folder.is_symlink() or file.is_symlink() or not file.is_file():
        raise ValueError("unknown or damaged page job")
    data = file.read_bytes()
    if hashlib.sha256(data).hexdigest() != job_id:
        raise ValueError("damaged page job record")
    try:
        job = json.loads(data)
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError("unreadable page job record") from None
    if (not isinstance(job, dict) or not isinstance(job.get("outputs"), dict)
            or not job["outputs"] or not isinstance(job.get("required"), dict)
            or "old_log" not in job or "new_log" not in job):
        raise ValueError("invalid page job record")
    return job


def _matches(path: Path, digest: str | None) -> bool:
    if path.is_symlink():
        return False
    if digest is None:
        return not path.exists()
    return path.is_file() and file_sha256(path) == digest


def _navigation_receipt(folder: Path, rel: str) -> Path:
    return folder / ("nav-" + hashlib.sha256(rel.encode()).hexdigest())


def _pending(vault: Path, job: dict) -> list[tuple[Path, Path]]:
    """Check every output, dependency and the log before any further publication."""
    folder = vault / OPEN_PAGES
    pending = []
    for i, (rel, digest) in enumerate(job["outputs"].items()):
        path = vault / rel
        _public_path(vault, path)
        if (path.parent.parent != vault or path.parent.name not in PAGE_FOLDERS.values()
                or path.name in RESERVED or path.suffix != ".md"):
            raise ValueError("invalid page job target")
        staged = folder / str(i)
        if staged.exists() or staged.is_symlink():
            if not _matches(staged, digest):
                raise ValueError(f"damaged staged page: {rel}")
            # A crash between link and unlink leaves two names for our own file.
            if path.exists() and not path.samefile(staged):
                raise ValueError(f"foreign file at {rel}")
            pending.append((staged, path))
        elif not _matches(path, digest):
            raise ValueError(f"published page changed or missing: {rel}")
    log, staged = vault / "log.md", folder / "log"
    if staged.exists() or staged.is_symlink():
        if not _matches(staged, job["new_log"]) or not _matches(log, job["old_log"]):
            raise ValueError("log changed since the page job started")
        pending.append((staged, log))
    elif not _matches(log, job["new_log"]):
        raise ValueError("published log changed or missing")
    for rel, digest in job["required"].items():
        target = vault / rel
        _public_path(vault, target)
        if target == log:
            continue  # Checked above, including the job's own log update.
        if not _matches(target, digest):
            receipt = _navigation_receipt(folder, rel)
            if (target.name == "index.md" and target.is_file() and not receipt.is_symlink()
                    and receipt.is_file() and receipt.read_bytes() == file_sha256(target).encode()):
                continue
            raise ValueError(f"required target changed or missing: {rel}")
    return pending


def page_action(vault: Path) -> tuple[str | None, str] | None:
    """Give doctor the next safe action without writing or reading an unfinished index."""
    folder = vault / OPEN_PAGES
    if not folder.exists() and not folder.is_symlink():
        return None
    job_id = None
    try:
        if any(p.is_symlink() for p in (folder, folder.parent, folder.parent.parent)):
            raise ValueError
        record, = folder.glob("*.json")
        if not re.fullmatch("[0-9a-f]{64}", record.stem):
            raise ValueError
        job_id = record.stem
        job = _record(folder, job_id)
        pending = _pending(vault, job)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        reason = str(exc) if job_id and type(exc) is ValueError and str(exc) else "check private job files"
        return job_id, f"conflict: {reason}; save foreign work separately and restore the expected state manually"
    step = f"{len(pending)} file(s) pending" if pending else "index pending"
    return job_id, f"{step}; run pages resume {job_id}"


def _finish(vault: Path, job_id: str) -> PageResult:
    folder = vault / OPEN_PAGES
    try:
        job = _record(folder, job_id)
        for staged, path in _pending(vault, job):
            safe_dir(vault, path.parent)
            if path == vault / "log.md" and job["old_log"] is not None:
                if not _matches(path, job["old_log"]):
                    raise ValueError("log changed")
                os.replace(staged, path)
            else:
                if not path.exists() or not path.samefile(staged):
                    os.link(staged, path)  # Atomic, exclusive, never replace another writer's file.
                staged.unlink()
        _pending(vault, job)

        def remember_navigation(path: Path, text: str) -> None:
            # A linked index can already have been replaced when the FTS update fails.
            rel = path.relative_to(vault).as_posix()
            if rel in job["required"]:
                data = text.replace("\n", os.linesep).encode()
                atomic_write_bytes(_navigation_receipt(folder, rel), hashlib.sha256(data).hexdigest().encode())

        rebuild_index(vault, before_navigation_write=remember_navigation)
        # All staged bytes have moved out. Keep only the receipt, never page copies.
        folder.rename(folder.parent / job_id)
        return PageResult(job_id, list(job["outputs"]))
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        raise IncompleteBundleError(f"Bestand unvollständig: page job {job_id}; run doctor") from exc


def apply_pages(vault: Path, pages: list[dict], expected: str) -> PageResult:
    require_complete(vault)
    if not (vault / ".sb.lock").exists():
        _checked(vault, pages, expected)  # A rejected first write must not create even the lock.
    with write_lock(vault):
        paths, required = _checked(vault, pages, expected)
        job_id = _stage(vault, pages, paths, required)
        return _finish(vault, job_id)


def resume_pages(vault: Path, job_id: str) -> PageResult:
    if not re.fullmatch("[0-9a-f]{64}", job_id):
        raise ValueError("expected a page job ID")
    with vault_lock(vault, resuming_pages=True):
        if not is_bundle(vault):
            raise FileNotFoundError("missing bundle")
        parent = vault / PAGE_JOBS
        if parent.parent.is_symlink() or parent.is_symlink():
            raise ValueError("unsafe page job directory")
        if (vault / OPEN_PAGES).exists() or (vault / OPEN_PAGES).is_symlink():
            return _finish(vault, job_id)
        receipt = _record(parent / job_id, job_id)
        return PageResult(job_id, list(receipt["outputs"]))
