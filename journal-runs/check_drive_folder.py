#!/usr/bin/env python3
"""Print the Drive folder id for the memdate store (runbook Step 3).

The adapter takes a folder ID, not a name — the ID lives in
drive_folder.json (written when the folder was created).
"""
import json
from pathlib import Path

from drive_adapter import DriveStorageAdapter

if __name__ == "__main__":
    folder_id = json.loads(
        (Path(__file__).parent / "drive_folder.json").read_text()
    )["folder_id"]
    print(DriveStorageAdapter(folder_id).folder_id)
