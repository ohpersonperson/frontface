"""Google Drive backend for memdate's StorageAdapter.

A real implementation of the seam ``memdate.adapters.GoogleDriveAdapter``
only documents: it shells out to the Google Workspace CLI
(``/opt/hatch/bin/hatch_gws_cli drive ...``), which owns authentication —
this module never touches credentials, keys, or tokens.

Mapping
-------
* The memdate store root is one Drive folder (``folder_id``).
* Store-relative paths (``"journals/raw.md"``) map to Drive files/folders
  resolved by name, segment by segment, from that root folder.
* Folders are created on demand by ``write``/``makedirs``/``move``.
* Drive has no native append: ``append`` downloads the file, appends
  locally, and re-uploads (``files update --upload``).
* ``digest`` downloads the bytes and hashes them with SHA-256.
* ``move`` uses ``files update`` with ``addParents``/``removeParents``
  (plus a rename when the basename changes). A destination file that
  already exists is trashed first, mirroring ``shutil.move`` overwrite.
* ``list_files`` returns file names only (no folders, no recursion),
  sorted — mirroring ``LocalFilesystemAdapter``.

All Drive traffic goes through a small in-memory listing cache (parent
folder id -> {name: (id, mimeType)}). A lookup miss refreshes the
listing once before concluding the entry is absent; any mutation
(create/move/trash) invalidates the affected cache entries. The cache
lives only for the process lifetime; nothing is persisted locally.

Staging: uploads/downloads pass through temp files under
``~/workspace/frontface/journal-runs/.drive-staging`` (the CLI requires
paths inside the home directory; ``/tmp`` paths fail). Staged files are
removed after each call.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

try:
    from memdate.adapters import StorageAdapter, StorageError
except ImportError:  # memdate is source-only here, not pip-installed
    sys.path.insert(
        0,
        os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "memdate", "src"
        ),
    )
    from memdate.adapters import StorageAdapter, StorageError

FOLDER_MIME = "application/vnd.google-apps.folder"
DEFAULT_CLI = "/opt/hatch/bin/hatch_gws_cli"
_STAGING = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".drive-staging"
)


class DriveStorageAdapter(StorageAdapter):
    """memdate StorageAdapter backed by a Google Drive folder."""

    def __init__(self, folder_id: str, cli: str = DEFAULT_CLI) -> None:
        if not folder_id:
            raise StorageError("DriveStorageAdapter needs a folder id.")
        self.folder_id = folder_id
        self.cli = cli
        # parent folder id -> {name: (file id, mimeType)}
        self._children: dict[str, dict[str, tuple[str, str]]] = {}
        os.makedirs(_STAGING, exist_ok=True)

    # -- CLI plumbing ---------------------------------------------------

    def _run(self, *args: str) -> dict:
        """Run one CLI call, return parsed JSON stdout ({} if none)."""
        try:
            proc = subprocess.run(
                [self.cli, "drive", *args],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise StorageError(f"Drive CLI failed to run: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            raise StorageError(
                "Drive CLI error: " + (detail[0] if detail else "unknown error")
            )
        out = proc.stdout.strip()
        if not out:
            return {}
        try:
            parsed = json.loads(out)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _list_children(
        self, parent_id: str, *, refresh: bool = False
    ) -> dict[str, tuple[str, str]]:
        """{name: (id, mimeType)} of non-trashed children of a folder."""
        if not refresh and parent_id in self._children:
            return self._children[parent_id]
        result = self._run(
            "files",
            "list",
            "--params",
            json.dumps(
                {
                    "q": f"'{parent_id}' in parents and trashed=false",
                    "pageSize": 1000,
                    "fields": "files(id,name,mimeType)",
                }
            ),
        )
        children = {
            f["name"]: (f["id"], f["mimeType"])
            for f in result.get("files", [])
            if "name" in f and "id" in f
        }
        self._children[parent_id] = children
        return children

    def _find(
        self, parent_id: str, name: str
    ) -> tuple[str, str] | None:
        """(id, mimeType) of a child by name; refreshes once on a miss."""
        hit = self._list_children(parent_id).get(name)
        if hit is None:
            hit = self._list_children(parent_id, refresh=True).get(name)
        return hit

    def _invalidate(self, *parent_ids: str) -> None:
        for pid in parent_ids:
            self._children.pop(pid, None)

    # -- path handling --------------------------------------------------

    @staticmethod
    def _split(path: str) -> list[str]:
        """Store-relative path -> segments. Rejects escapes."""
        if path in ("", "/"):
            return []
        parts = [p for p in path.strip("/").split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            raise StorageError(f"Path escapes the memory root: {path!r}.")
        return parts

    def _resolve_dir(self, path: str, *, create: bool = False) -> str | None:
        """Folder id for a directory path, or None if absent."""
        parent_id = self.folder_id
        for name in self._split(path):
            hit = self._find(parent_id, name)
            if hit is None:
                if not create:
                    return None
                parent_id = self._create_folder(parent_id, name)
                continue
            file_id, mime = hit
            if mime != FOLDER_MIME:
                return None  # a file sits where a directory is expected
            parent_id = file_id
        return parent_id

    def _resolve_file(self, path: str) -> tuple[str, str] | None:
        """(id, mimeType) for a file path, or None if absent/not a file."""
        parts = self._split(path)
        if not parts:
            return None
        parent_id = self._resolve_dir("/".join(parts[:-1]))
        if parent_id is None:
            return None
        hit = self._find(parent_id, parts[-1])
        if hit is None or hit[1] == FOLDER_MIME:
            return None
        return hit

    def _resolve_any(self, path: str) -> tuple[str, str] | None:
        """(id, mimeType) for a file or folder path, or None."""
        parts = self._split(path)
        if not parts:
            return (self.folder_id, FOLDER_MIME)
        parent_id = self._resolve_dir("/".join(parts[:-1]))
        if parent_id is None:
            return None
        return self._find(parent_id, parts[-1])

    def _create_folder(self, parent_id: str, name: str) -> str:
        result = self._run(
            "files",
            "create",
            "--params",
            json.dumps({"ignoreDefaultVisibility": True}),
            "--json",
            json.dumps(
                {
                    "name": name,
                    "mimeType": FOLDER_MIME,
                    "parents": [parent_id],
                }
            ),
        )
        file_id = result.get("id")
        if not file_id:
            raise StorageError(f"Drive did not return an id for folder {name!r}.")
        self._children.setdefault(parent_id, {})[name] = (file_id, FOLDER_MIME)
        return file_id

    # -- raw Drive I/O ---------------------------------------------------

    def _download_bytes(self, file_id: str) -> bytes:
        fd, tmp = tempfile.mkstemp(dir=_STAGING, prefix="dl-")
        os.close(fd)
        try:
            self._run(
                "files",
                "get",
                "--params",
                json.dumps({"fileId": file_id, "alt": "media"}),
                "--output",
                tmp,
            )
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def _upload_new(self, parent_id: str, name: str, data: bytes) -> str:
        fd, tmp = tempfile.mkstemp(
            dir=_STAGING, prefix="up-", suffix=".md" if name.endswith(".md") else ".txt"
        )
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            result = self._run(
                "+upload", tmp, "--parent", parent_id, "--name", name
            )
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        file_id = result.get("id")
        if not file_id:
            raise StorageError(f"Drive did not return an id for upload {name!r}.")
        self._children.setdefault(parent_id, {})[name] = (
            file_id,
            "text/markdown" if name.endswith(".md") else "text/plain",
        )
        return file_id

    def _upload_replace(self, file_id: str, name: str, data: bytes) -> None:
        fd, tmp = tempfile.mkstemp(
            dir=_STAGING, prefix="up-", suffix=".md" if name.endswith(".md") else ".txt"
        )
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            self._run(
                "files",
                "update",
                "--params",
                json.dumps({"fileId": file_id}),
                "--upload",
                tmp,
                "--upload-content-type",
                "text/markdown" if name.endswith(".md") else "text/plain",
            )
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def _parents_of(self, file_id: str) -> list[str]:
        result = self._run(
            "files",
            "get",
            "--params",
            json.dumps({"fileId": file_id, "fields": "parents"}),
        )
        return list(result.get("parents", []))

    # -- StorageAdapter --------------------------------------------------

    def read(self, path: str) -> str | None:
        hit = self._resolve_file(path)
        if hit is None:
            return None
        return self._download_bytes(hit[0]).decode("utf-8")

    def write(self, path: str, text: str) -> None:
        parts = self._split(path)
        if not parts:
            raise StorageError("Cannot write to the memory root itself.")
        parent_id = self._resolve_dir("/".join(parts[:-1]), create=True)
        assert parent_id is not None  # create=True always resolves
        name = parts[-1]
        hit = self._find(parent_id, name)
        data = text.encode("utf-8")
        if hit is not None and hit[1] != FOLDER_MIME:
            self._upload_replace(hit[0], name, data)
        elif hit is not None:
            raise StorageError(f"Cannot write file over folder: {path!r}.")
        else:
            self._upload_new(parent_id, name, data)

    def append(self, path: str, text: str) -> None:
        # Drive has no native append: download, append locally, re-upload.
        current = self.read(path)
        self.write(path, (current or "") + text)

    def exists(self, path: str) -> bool:
        return self._resolve_any(path) is not None

    def makedirs(self, path: str) -> None:
        self._resolve_dir(path, create=True)

    def move(self, src: str, dst: str) -> None:
        src_hit = self._resolve_any(src)
        if src_hit is None:
            raise StorageError(f"Move source does not exist: {src!r}.")
        src_id, _ = src_hit
        src_parts = self._split(src)
        dst_parts = self._split(dst)
        if not dst_parts:
            raise StorageError("Cannot move onto the memory root itself.")
        src_parent_id = self._resolve_dir("/".join(src_parts[:-1]))
        dst_parent_id = self._resolve_dir("/".join(dst_parts[:-1]), create=True)
        assert dst_parent_id is not None
        dst_name = dst_parts[-1]
        # Mirror shutil.move: an existing destination file is replaced.
        dst_hit = self._find(dst_parent_id, dst_name)
        if dst_hit is not None:
            self._trash_id(dst_hit[0])
            self._invalidate(dst_parent_id)
        self._reparent(src_id, dst_parent_id)
        if src_parts[-1] != dst_name:
            self._rename(src_id, dst_parent_id, dst_name)
        self._invalidate(src_parent_id or "", dst_parent_id)

    def _reparent(self, file_id: str, dst_parent_id: str) -> None:
        """Move a file to another folder, tolerating CLI stalls.

        The parents update sometimes stalls past the timeout even
        though the server applied the change — and sometimes it
        genuinely does not apply. After a failure we wait, check where
        the file actually is, and retry once with fresh parents.
        """
        for _ in range(2):
            parents = self._parents_of(file_id)
            if dst_parent_id in parents:
                return  # already where it belongs
            try:
                self._run(
                    "files",
                    "update",
                    "--params",
                    json.dumps(
                        {
                            "fileId": file_id,
                            "addParents": dst_parent_id,
                            "removeParents": ",".join(parents),
                        }
                    ),
                )
                return
            except StorageError:
                time.sleep(5)
                if dst_parent_id in self._parents_of(file_id):
                    return  # applied server-side despite the stall
        raise StorageError(
            f"Drive reparent did not land for file {file_id!r}."
        )

    def _rename(self, file_id: str, parent_id: str, new_name: str) -> None:
        """Rename a file, tolerating a CLI stall the same way."""
        for _ in range(2):
            try:
                self._run(
                    "files",
                    "update",
                    "--params",
                    json.dumps({"fileId": file_id}),
                    "--json",
                    json.dumps({"name": new_name}),
                )
                return
            except StorageError:
                time.sleep(5)
                hit = self._list_children(parent_id, refresh=True).get(new_name)
                if hit is not None and hit[0] == file_id:
                    return  # renamed server-side despite the stall
        raise StorageError(
            f"Drive rename to {new_name!r} did not land for file {file_id!r}."
        )

    def list_files(self, path: str) -> list[str]:
        dir_id = self._resolve_dir(path)
        if dir_id is None:
            return []
        return sorted(
            name
            for name, (_, mime) in self._list_children(dir_id).items()
            if mime != FOLDER_MIME
        )

    def digest(self, path: str) -> str:
        hit = self._resolve_file(path)
        if hit is None:
            raise StorageError(f"Cannot digest missing file: {path!r}.")
        return hashlib.sha256(self._download_bytes(hit[0])).hexdigest()

    # -- convenience (not part of the ABC) --------------------------------

    def _trash_id(self, file_id: str) -> None:
        self._run(
            "files",
            "update",
            "--params",
            json.dumps({"fileId": file_id}),
            "--json",
            json.dumps({"trashed": True}),
        )

    def trash(self, path: str) -> None:
        """Move a store path to the Drive trash (recoverable)."""
        hit = self._resolve_any(path)
        if hit is None:
            return
        parts = self._split(path)
        parent_id = self._resolve_dir("/".join(parts[:-1]))
        self._trash_id(hit[0])
        self._invalidate(parent_id or "")
