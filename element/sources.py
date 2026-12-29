"""Explicit, bounded data retrieval. No telemetry, model inference, or uploads."""

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import requests

from .crystals import COD_DIGESTS, read_structures


def catalog(query=""):
    def item(key, name, url, license, access, enabled=False):
        return dict(id=key, name=name, url=url, license=license, access=access, download=enabled)

    sources = [
        item(
            "cod",
            "Crystallography Open Database",
            "https://www.crystallography.net/cod/tips.php",
            "CC0, cite original structural studies",
            "Public CIF by seven-digit COD ID",
            True,
        ),
        item(
            "mp",
            "Materials Project",
            "https://materialsproject.org/about/terms",
            "Materials Project terms, attribute and indicate changes. No redistribution by Element.",
            "MP_API_KEY, single mp-… structure via summary API",
            True,
        ),
        item(
            "wbm",
            "Matbench Discovery • WBM",
            "https://doi.org/10.6084/m9.figshare.22715158",
            "CC BY 4.0, Riebesell et al.",
            "Pinned public summary and chgnet tables, 2026-11-19",
            True,
        ),
        item(
            "alexandria",
            "Alexandria Materials Database",
            "https://alexandria.icams.rub.de/about.html",
            "CC BY 4.0, cite Alexandria and specify changes",
            "Public archives, catalog only",
        ),
        item(
            "matbench",
            "Matbench",
            "https://github.com/materialsproject/matbench",
            "MIT code. Review each underlying dataset separately.",
            "Catalog only, no bundled labels",
        ),
        item(
            "mptrj",
            "Materials Project Trajectory",
            "https://doi.org/10.6084/m9.figshare.23713842",
            "MIT per DataCite, also consult MP terms",
            "Public training archive, catalog only",
        ),
    ]
    return [s for s in sources if query.lower() in " ".join(str(v) for v in s.values()).lower()]


def _request(source, identifier):
    if source == "cod" and re.fullmatch(r"[0-9]{7}", identifier):
        url = f"https://qiserver.ugr.es/cod/{identifier}.cif"
        return url, f"{identifier}.cif", COD_DIGESTS.get(identifier)
    if source == "mp" and re.fullmatch(r"mp-[1-9][0-9]{0,10}", identifier):
        url = "https://api.materialsproject.org/materials/summary/"
        url += f"?material_ids={identifier}&_fields=material_id,last_updated,structure&_limit=1"
        return url, f"{identifier}.json", None
    if source == "wbm":
        from .wbm import FILES

        if identifier in FILES:
            file_id, digest = FILES[identifier]
            return (
                f"https://api.figshare.com/v2/file/download/{file_id}",
                f"{identifier}.csv.gz",
                digest,
            )
    raise ValueError("Expected cod <7 digits>, mp mp-<number>, or wbm summary|chgnet")


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _transfer(url, part, headers, pinned):
    """Restart on untrusted partials or ignored Range, validate Content-Range before append."""
    validator = part.with_name(part.name + ".validator")
    previous = validator.read_text() if validator.is_file() else ""
    start = part.stat().st_size if part.exists() and (pinned or previous) else 0
    if start:
        headers["Range"] = f"bytes={start}-"
        if previous:
            headers["If-Range"] = previous
    with requests.get(
        url, headers=headers, stream=True, timeout=(10, 45), allow_redirects="X-API-KEY" not in headers
    ) as response:
        if response.status_code == 416 and start:
            # Stale partial, retry next invocation from zero.
            part.unlink()
            raise ValueError("Server rejected resume offset. Retry from zero.")
        response.raise_for_status()
        if (
            response.status_code not in (200, 206)
            or response.headers.get("Content-Encoding", "identity") != "identity"
        ):
            raise ValueError("Unexpected download response")
        total = int(response.headers.get("Content-Length", "0"))
        if response.status_code == 206:
            bounds = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
            if not bounds or int(bounds[1]) != start or int(bounds[2]) + 1 != int(bounds[3]):
                raise ValueError("Inconsistent server byte range")
            total = int(bounds[3])
        else:
            start = 0
        maximum = 32 * 1024**2
        if total > maximum:
            raise ValueError("Single-object download exceeds 32 MiB")
        tag = response.headers.get("ETag") or response.headers.get("Last-Modified") or ""
        if start and previous and tag and previous != tag:
            part.unlink()
            raise ValueError("Object changed on server. Retry from zero.")
        with part.open("ab" if start else "wb") as stream:
            validator.write_text(tag)
            for chunk in response.iter_content(chunk_size=65536):
                if stream.tell() + len(chunk) > maximum:
                    raise ValueError("Download exceeded 32 MiB")
                stream.write(chunk)
            if total and stream.tell() != total:
                raise ValueError("Partial archive retained for resumption")
        validator.unlink(missing_ok=True)


def download(source, identifier, directory, sha256=None):
    """Select by archive ID. First-seen and pinned integrity are recorded separately."""
    source = source.lower()
    identifier = str(identifier)
    url, name, pin = _request(source, identifier)
    if sha256 and (not re.fullmatch("[a-fA-F0-9]{64}", sha256) or (pin and pin != sha256.lower())):
        raise ValueError("Invalid or conflicting SHA-256 pin")
    pin = pin or (sha256.lower() if sha256 else None)
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / name
    metadata = folder / (name + ".manifest.json")
    if path.exists():
        actual = _digest(path)
        old = json.loads(metadata.read_text()) if metadata.exists() else {}
        if actual != (pin or old.get("sha256")):
            raise ValueError("Cached object diverges from its pinned checksum or has no manifest")
        if old and old.get("sha256") == actual and old.get("url") == url:
            return {**old, "path": str(path), "cached": True}
    else:
        headers = {"Accept-Encoding": "identity"}
        if source == "mp":
            key = os.environ.get("MP_API_KEY")
            if not key:
                raise ValueError("Set MP_API_KEY in the local environment to retrieve this MP record")
            headers["X-API-KEY"] = key
        # Retain the file suffix for validation while keeping partials out of the index.
        part = folder / (".partial-" + name)
        if not pin or not part.is_file() or _digest(part) != pin:
            _transfer(url, part, headers, pin)
        actual = _digest(part)
        if pin and actual != pin:
            part.unlink()
            raise ValueError("Downloaded object failed SHA-256 verification")
        if source != "wbm":
            try:
                rows = list(read_structures(part))
                if len(rows) != 1 or rows[0].info["source_id"] != identifier:
                    raise ValueError("Archive response does not identify the requested crystal")
            except Exception:
                part.unlink(missing_ok=True)
                raise
        part.replace(path)
    if source == "wbm":
        from .wbm import VERSION

        version = VERSION
    else:
        version = next(read_structures(path)).info["version"]
    entry = next(s for s in catalog() if s["id"] == source)
    record = dict(
        source=entry["name"],
        source_id=identifier,
        url=url,
        path=str(path),
        sha256=actual,
        checksum=actual,
        version=version,
        license=entry["license"],
        bytes=path.stat().st_size,
        integrity="pinned SHA-256" if pin else "first-seen SHA-256, no external pin",
        retrieved=datetime.now(timezone.utc).isoformat(),
    )
    staged = metadata.with_suffix(".tmp")
    staged.write_text(json.dumps(record, indent=2) + "\n")
    staged.replace(metadata)
    return {**record, "cached": False}
