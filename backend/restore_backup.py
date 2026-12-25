#!/usr/bin/env python3
"""Bring a dotindot backup back. Run it on the server, in the backend folder, with the app stopped:

    pm2 stop dotindot-backend
    python restore_backup.py dotindot-backup-2026-12-25-0130.dotbak --check     # only look: does it open, what's inside
    python restore_backup.py dotindot-backup-2026-12-25-0130.dotbak             # into the (empty) database named in .env
    pm2 start dotindot-backend

It asks for the backup password. The whole file is opened and counted before anything is written, so a damaged file changes nothing.
A database that has data already is left alone unless you add --replace, and then you have to type its name.
On a new server: set the app up first (git, .env, packages), then run this.
"""
import argparse
import getpass
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import backup_file as bf  # noqa: E402

BATCH = 500


def say(text: str = "") -> None:
    print(text, flush=True)


def stop(text: str) -> None:
    say(f"\n✗ {text}")
    raise SystemExit(1)


def env_file() -> Path:
    return Path(os.environ.get("DOTINDOT_ENV") or HERE / ".env")


def folders() -> dict:
    repo = HERE.parent
    return {"uploads": Path(os.environ.get("UPLOAD_DIR") or HERE / "uploads"), "private": Path(os.environ.get("PRIVATE_FILES_DIR") or repo / "private"),
            "website-media": Path(os.environ.get("WEBSITE_MEDIA_DIR") or repo / "website" / "media")}


def set_key(key: str) -> None:
    """Put the key that opens the saved passwords into .env; the file as it was stays next to it."""
    p = env_file()
    old = p.read_text() if p.exists() else ""
    if p.exists():
        shutil.copy2(p, p.with_name(f"{p.name}.before-restore-{time.strftime('%Y%m%d-%H%M%S')}"))
    lines = [x for x in old.splitlines() if not x.startswith("CRED_ENCRYPTION_KEY=")]
    p.write_text("\n".join([*lines, f"CRED_ENCRYPTION_KEY={key}"]) + "\n")
    os.chmod(p, 0o600)


def main() -> None:
    a = argparse.ArgumentParser(description="Bring a dotindot backup back.", epilog="Stop the app first: pm2 stop dotindot-backend")
    a.add_argument("file", help="the .dotbak file")
    a.add_argument("--check", action="store_true", help="only open it and show what's inside")
    a.add_argument("--replace", action="store_true", help="empty the database first (asks you to type its name)")
    a.add_argument("--no-files", action="store_true", help="only the data, not the uploaded files")
    a.add_argument("--yes", action="store_true", help="don't ask (for scripts; the password comes from BACKUP_PASSWORD)")
    o = a.parse_args()
    if not os.path.isfile(o.file):
        stop(f"There's no file {o.file}")
    password = os.environ.get("BACKUP_PASSWORD") or getpass.getpass("Backup password: ")
    say("Opening the backup and counting everything in it…")
    try:
        with open(o.file, "rb") as f:
            back = bf.read(f, password=password)
    except (bf.WrongPassword, bf.Damaged) as e:
        stop(str(e))
    total, files = sum(back["docs"].values()), sum(x["count"] for x in back["files"].values())
    say(f"✓ Made {back['made_at'][:16].replace('T', ' ')} (India time): {total:,} records in {len(back['docs'])} collections, {files:,} files")
    for name in ("clients", "projects", "billing_docs", "transactions", "leads", "users", "password_entries"):
        if back["docs"].get(name):
            say(f"    {name.replace('_', ' ')}: {back['docs'][name]:,}")
    if back["lost"]:
        say(f"  {len(back['lost'])} files couldn't be read when it was made: {', '.join(back['lost'][:5])}")
    if o.check:
        say("\nNothing was changed.")
        return

    from dotenv import load_dotenv
    load_dotenv(env_file())
    if not os.environ.get("MONGO_URL") or not os.environ.get("DB_NAME"):
        stop(f"MONGO_URL and DB_NAME aren't set. Put them into {env_file()} first.")
    import pymongo
    from bson import decode_all
    from bson.codec_options import CodecOptions
    from bson.raw_bson import RawBSONDocument
    raw = CodecOptions(document_class=RawBSONDocument)
    mc = pymongo.MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=15000)
    d = mc[os.environ["DB_NAME"]]
    try:
        there = {n: d[n].estimated_document_count() for n in d.list_collection_names() if not n.startswith("system.")}
    except pymongo.errors.PyMongoError as e:
        stop(f"The database didn't answer: {str(e)[:200]}")
    busy = {n: c for n, c in there.items() if c}
    if busy and not o.replace:
        stop(f"The database “{d.name}” already has data ({sum(busy.values()):,} records). Nothing was changed. "
             "To throw that away and put the backup in its place, run it again with --replace.")
    if busy and not o.yes:
        say(f"\nThis deletes everything in the database “{d.name}” ({sum(busy.values()):,} records) and puts the backup in its place.")
        if input(f"Type {d.name} to go on: ").strip() != d.name:
            stop("Nothing was changed.")
    for n in there:
        d[n].drop()

    say("Putting the records back…")

    def records(name: str, data: bytes, n: int) -> None:
        docs = decode_all(data, raw)
        for i in range(0, len(docs), BATCH):
            d[name].insert_many(docs[i:i + BATCH], ordered=False)
        if not n:
            d.create_collection(name)

    where = folders()

    def one_file(root: str, rel: str, data: bytes, when: float) -> None:
        if o.no_files or root not in where:
            return
        base = where[root].resolve()
        full = (base / rel).resolve()
        if base not in full.parents:
            return
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(data)
        if when:
            os.utime(full, (when, when))

    with open(o.file, "rb") as f:
        bf.read(f, password=password, on_records=records, on_file=one_file)
    wrong = {n: (c, d[n].count_documents({})) for n, c in back["docs"].items() if d[n].count_documents({}) != c}
    if wrong:
        stop("Some records didn't come back: " + ", ".join(f"{n} {b} of {w}" for n, (w, b) in wrong.items()))
    say(f"✓ {total:,} records are back in “{d.name}”" + ("" if o.no_files else f", {files:,} files too"))

    key = back["secret"].get("CRED_ENCRYPTION_KEY") or ""
    if key and key != os.environ.get("CRED_ENCRYPTION_KEY"):
        say("\nThe saved passwords in this backup need the key from the old server.")
        if o.yes or input(f"Put it into {env_file()} now? [Y/n] ").strip().lower() in ("", "y", "yes"):
            set_key(key)
            say(f"✓ Done. The file as it was is kept next to it (…before-restore…).")
        else:
            say("Without it, saved passwords and connected accounts can't be opened.")
    say("\nStart the app again: pm2 start dotindot-backend")
    if back["about"].get("version"):
        say(f"(The backup was made with version {back['about']['version']} of the app.)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        stop("Stopped. If records were being put back, run it again with --replace.")
