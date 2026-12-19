"""Back up local kitchen records; restore a verified archive into a new directory."""
import argparse
from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from filelock import FileLock

FILES = ("waste_log.csv", "donation_log.csv", "kitchen.sqlite3")


def backup(data, archive):
    with ExitStack() as locks, tempfile.TemporaryDirectory() as temp:
        for name in FILES[:2]:
            locks.enter_context(FileLock(str(data / name) + ".lock"))
        files = [data / name for name in FILES[:2] if (data / name).exists()]
        if (data / FILES[2]).exists():
            snapshot = Path(temp) / FILES[2]
            with closing(sqlite3.connect(data / FILES[2])) as src, closing(sqlite3.connect(snapshot)) as dest:
                src.backup(dest)
            files.append(snapshot)
        if not files:
            raise ValueError("No kitchen records found.")
        with ZipFile(archive, "x", ZIP_DEFLATED) as out:
            for file in files:
                out.write(file, file.name)


def restore(archive, target):
    with ZipFile(archive) as src:
        names = src.namelist()
        if not names or len(names) != len(set(names)) or set(names) - set(FILES) or src.testzip():
            raise ValueError("Invalid kitchen backup.")
        target.mkdir(parents=True, exist_ok=False)
        for name in names:
            (target / name).write_bytes(src.read(name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("archive", type=Path)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    parser.add_argument("--into", type=Path)
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.data, args.archive)
    elif args.into:
        restore(args.archive, args.into)
    else:
        parser.error("Restore requires --into NEW_DIRECTORY")
