"""End-to-end verification of DriveStorageAdapter against the real
memdate-journals Drive folder. No mocks: every check hits Drive.

Checks (each printed PASS/FAIL):
  1. write + read round-trip in scratch dir __adapter-test__
  2. append (download + append + re-upload) and read-back
  3. digest matches hashlib.sha256 of the expected bytes
  4. list_files (files only, sorted, no folders)
  5. exists: true for file and folder, false for missing
  6. makedirs nested
  7. move (relocate + rename), read after move, old path gone
  8. memdate integration: ensure_layout + capture() x2 via the adapter;
     entry confirmed in Drive through a raw CLI `files get` download;
     second capture keeps the first entry as a strict prefix
  9. cleanup: trash __adapter-test__, test/, DROP/; root listing empty

Usage: python3 verify_drive_adapter.py
Exit code 0 only if every check passes.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "memdate", "src"))

from drive_adapter import DriveStorageAdapter  # noqa: E402
from memdate import MemoryConfig, capture, ensure_layout, read_raw  # noqa: E402

CLI = "/opt/hatch/bin/hatch_gws_cli"
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def cli(*args: str) -> dict:
    proc = subprocess.run(
        [CLI, "drive", *args], capture_output=True, text=True, timeout=120
    )
    if proc.returncode != 0:
        raise RuntimeError(f"CLI failed: {(proc.stderr or proc.stdout).strip()[:200]}")
    return json.loads(proc.stdout) if proc.stdout.strip() else {}


def main() -> int:
    with open(os.path.join(HERE, "drive_folder.json"), encoding="utf-8") as f:
        folder = json.load(f)
    folder_id = folder["folder_id"]
    store = DriveStorageAdapter(folder_id)

    # 1. write + read
    store.write("__adapter-test__/a.txt", "hello\n")
    check("write+read round-trip", store.read("__adapter-test__/a.txt") == "hello\n")

    # 2. append
    store.append("__adapter-test__/a.txt", "world\n")
    after_append = store.read("__adapter-test__/a.txt")
    check("append", after_append == "hello\nworld\n", f"got {after_append!r}")

    # 3. digest
    expected = hashlib.sha256(b"hello\nworld\n").hexdigest()
    got_digest = store.digest("__adapter-test__/a.txt")
    check("digest matches sha256", got_digest == expected, got_digest[:16])

    # 4. list_files (write a second file + a subfolder first)
    store.write("__adapter-test__/b.txt", "bee\n")
    store.makedirs("__adapter-test__/sub")
    listed = store.list_files("__adapter-test__")
    check(
        "list_files files-only sorted",
        listed == ["a.txt", "b.txt"],
        f"got {listed}",
    )

    # 5. exists
    check(
        "exists true/false",
        store.exists("__adapter-test__/a.txt")
        and store.exists("__adapter-test__/sub")
        and not store.exists("__adapter-test__/nope.txt")
        and not store.exists("no-such-dir/x.txt"),
    )

    # 6. makedirs nested
    store.makedirs("__adapter-test__/deep/nested")
    check("makedirs nested", store.exists("__adapter-test__/deep/nested"))

    # 7. move (relocate + rename)
    store.move("__adapter-test__/b.txt", "__adapter-test__/deep/b-moved.txt")
    check(
        "move: read after move",
        store.read("__adapter-test__/deep/b-moved.txt") == "bee\n",
    )
    check(
        "move: old path gone, new listed",
        not store.exists("__adapter-test__/b.txt")
        and store.list_files("__adapter-test__/deep") == ["b-moved.txt"],
    )

    # 8. memdate integration
    cfg = MemoryConfig(root="drive:memdate-journals", domains=("test",))
    ensure_layout(cfg, adapter=store)
    r1 = capture(cfg, "test", "First verification capture.", adapter=store)
    raw1 = read_raw(cfg, "test", adapter=store)
    check(
        "memdate capture 1 lands in store",
        raw1 is not None and "First verification capture." in raw1,
        f"bytes_written={r1.bytes_written}",
    )
    # Confirm via a raw CLI download that the file is really in Drive.
    raw_id = store._resolve_file("test/raw.md")[0]  # noqa: SLF001
    tmp = os.path.join(HERE, ".drive-staging", "verify-raw.md")
    cli(
        "files", "get",
        "--params", json.dumps({"fileId": raw_id, "alt": "media"}),
        "--output", tmp,
    )
    with open(tmp, encoding="utf-8") as f:
        cli_text = f.read()
    os.unlink(tmp)
    check(
        "memdate capture confirmed via raw CLI download",
        "First verification capture." in cli_text,
    )
    r2 = capture(cfg, "test", "Second verification capture.", adapter=store)
    raw2 = read_raw(cfg, "test", adapter=store)
    check(
        "memdate capture 2 appends (prefix property)",
        raw2 is not None
        and raw1 is not None
        and raw2.startswith(raw1)
        and "Second verification capture." in raw2,
        f"bytes_written={r2.bytes_written}",
    )
    check(
        "memdate digest of raw.md",
        store.digest("test/raw.md")
        == hashlib.sha256(raw2.encode("utf-8")).hexdigest(),
    )

    # 9. cleanup: trash all scratch, confirm root is empty
    for scratch in ("__adapter-test__", "test", "DROP"):
        store.trash(scratch)
    remaining = store.list_files("")
    # list_files("") lists only files at root; also check no subfolders remain
    root_children = cli(
        "files", "list",
        "--params",
        json.dumps(
            {
                "q": f"'{folder_id}' in parents and trashed=false",
                "pageSize": 100,
                "fields": "files(id,name,mimeType)",
            }
        ),
    ).get("files", [])
    check(
        "cleanup: root empty after trash",
        remaining == [] and root_children == [],
        f"files={remaining} children={root_children}",
    )

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed.")
    if failed:
        print("FAILED: " + ", ".join(r[0] for r in failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
