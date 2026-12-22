"""실제 Docker나 운영 자료 없이 임시 DB와 빈 PDF만 사용한다."""
import io
import sqlite3
import stat
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import records


class OfflineRecordsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "records"
        (self.source / "uploads").mkdir(parents=True)
        self.file = self.source / "uploads/abc123def456.pdf"
        self.file.touch()
        self.archive = self.root / "offline.zip"
        self.recovered = self.root / "restored"
        with closing(sqlite3.connect(self.source / records.DBS[0])) as db:
            db.executescript("""
                CREATE TABLE run_access (run_id TEXT, deleted_at TEXT);
                INSERT INTO run_access VALUES ('abc123def456', NULL), ('000000000000', 'deleted');
                CREATE TABLE change_requests (id INTEGER);
                CREATE TABLE audit_logs (id INTEGER);
            """)
        with closing(sqlite3.connect(self.source / records.DBS[1])) as db:
            db.executescript("CREATE TABLE checkpoints (id INTEGER); CREATE TABLE writes (id INTEGER);")

    def pack(self):
        with self.archive.open("xb") as out:
            records._pack(self.source, out)

    def test_restore_after_integrity_check(self):
        self.pack()
        records.verify(self.archive)
        records.verify(self.archive, self.recovered)
        self.assertEqual(stat.S_IMODE(self.recovered.stat().st_mode), 0o700)
        for original in [self.source / f for f in records.DBS] + [self.file]:
            copy = self.recovered / original.relative_to(self.source)
            self.assertEqual(original.read_bytes(), copy.read_bytes())
            self.assertEqual(stat.S_IMODE(copy.stat().st_mode), 0o600)
        with self.assertRaises(records.Stop):
            records.verify(self.archive, self.source)
        with self.assertRaises(records.Stop):
            records.verify(self.archive, self.recovered)

    def test_docker_stdout_is_not_seekable(self):
        class Stream(io.BytesIO):
            def seek(self, *args):
                raise io.UnsupportedOperation()

            def tell(self):
                raise io.UnsupportedOperation()
        stream = Stream()
        records._pack(self.source, stream)
        self.archive.write_bytes(stream.getvalue())
        records.verify(self.archive)

    def test_reject_even_empty_existing_destination_and_symlink(self):
        self.pack()
        self.recovered.mkdir()
        link = self.root / "link"
        link.symlink_to(self.recovered)
        for path in (self.recovered, link):
            with self.assertRaises(records.Stop):
                records.verify(self.archive, path)
        self.assertEqual(list(self.recovered.iterdir()), [])

    def test_reject_unexpected_archive_member(self):
        self.pack()
        with ZipFile(self.archive, "a") as out:
            out.writestr("../outside", b"")
        with self.assertRaises(records.Stop):
            records.verify(self.archive, self.recovered)
        self.assertFalse(self.recovered.exists())
        self.assertFalse((self.root / "outside").exists())

    def test_reject_damaged_manifest(self):
        self.pack()
        bad = self.root / "bad.zip"
        with ZipFile(self.archive) as source, ZipFile(bad, "w") as out:
            for name in source.namelist():
                data = source.read(name)
                out.writestr(name, data if name != records.MANIFEST else b"x" * len(data))
        with self.assertRaises(records.Stop):
            records.verify(bad, self.recovered)
        self.assertFalse(self.recovered.exists())

    def test_reject_missing_upload_and_bad_sqlite_with_correct_digest(self):
        self.file.unlink()
        self.pack()
        with self.assertRaises(records.Stop):
            records.verify(self.archive, self.recovered)
        self.archive.unlink()
        self.file.touch()
        (self.source / records.DBS[1]).write_bytes(b"broken")
        self.pack()
        with self.assertRaises(sqlite3.DatabaseError):
            records.verify(self.archive, self.recovered)
        self.assertFalse(self.recovered.exists())

    def test_empty_unused_checkpoint(self):
        with closing(sqlite3.connect(self.source / records.DBS[0])) as db:
            db.executescript("DELETE FROM run_access")
        self.file.unlink()
        (self.source / records.DBS[1]).write_bytes(b"")
        self.pack()
        records.verify(self.archive, self.recovered)

    def test_refuse_write_journal_or_link(self):
        for suffix in ("-wal", "-journal"):
            sidecar = self.source / (records.DBS[0] + suffix)
            sidecar.write_bytes(b"unfinished")
            with self.assertRaises(records.Stop):
                records._pack(self.source, io.BytesIO())
            sidecar.unlink()
        (self.file.parent / "000000000000.pdf").symlink_to(self.file)
        with self.assertRaises(records.Stop):
            records._pack(self.source, io.BytesIO())

    @patch.dict("os.environ", DOCKER_HOST="unix:///dummy")
    @patch.object(records.subprocess, "run")
    @patch.object(records, "_docker")
    def test_offline_guard_and_read_only_mount(self, docker, run):
        for state, other in (("running", ""), ("exited", "busy")):
            docker.side_effect = ["unix:///dummy", "a" * 64, f"{state} sha256:stub qa_records", other]
            with self.assertRaises(records.Stop):
                records.backup(self.archive, "qa.env", "qa")
        run.assert_not_called()

        def simulate(cmd, *, stdout, **kwargs):
            self.assertIn("--network=none", cmd)
            self.assertIn("--read-only", cmd)
            self.assertIn("type=volume,source=qa_records,target=/records,readonly,volume-nocopy", cmd)
            records._pack(self.source, stdout)
            stdout.flush()
        run.side_effect = simulate
        docker.side_effect = ["unix:///dummy", "a" * 64, "exited sha256:stub qa_records", ""]
        records.backup(self.archive, "qa.env", "qa")
        self.assertEqual(stat.S_IMODE(self.archive.stat().st_mode), 0o600)
        with self.assertRaises(records.Stop):
            records.backup(self.archive, "qa.env", "qa")
        self.assertEqual(run.call_count, 1)
        records.verify(self.archive)


if __name__ == "__main__":
    unittest.main()
