import tempfile
import unittest
from pathlib import Path

from agent.file_manager import archive_processed_file


class ArchiveProcessedFileTests(unittest.TestCase):
    def test_moves_invoice_and_matching_metadata_sidecar(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            incoming = root / "incoming"
            processed = root / "processed"
            incoming.mkdir()
            invoice = incoming / "invoice.pdf"
            metadata = incoming / "invoice.meta.json"
            invoice.write_bytes(b"pdf contents")
            metadata.write_text('{"source": "test"}', encoding="utf-8")

            archived = archive_processed_file(invoice, processed)

            self.assertEqual(archived, processed / "invoice.pdf")
            self.assertEqual(archived.read_bytes(), b"pdf contents")
            self.assertTrue((processed / "invoice.meta.json").is_file())
            self.assertFalse(invoice.exists())
            self.assertFalse(metadata.exists())

    def test_does_not_overwrite_an_existing_filename(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            incoming = root / "incoming"
            processed = root / "processed"
            incoming.mkdir()
            processed.mkdir()
            (processed / "invoice.pdf").write_bytes(b"older invoice")
            invoice = incoming / "invoice.pdf"
            invoice.write_bytes(b"new invoice")

            archived = archive_processed_file(invoice, processed)

            self.assertEqual(archived.name, "invoice_1.pdf")
            self.assertEqual((processed / "invoice.pdf").read_bytes(), b"older invoice")
            self.assertEqual(archived.read_bytes(), b"new invoice")

    def test_does_not_overwrite_an_existing_metadata_sidecar(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            incoming = root / "incoming"
            processed = root / "processed"
            incoming.mkdir()
            processed.mkdir()
            (processed / "invoice.meta.json").write_text('{"version": 1}', encoding="utf-8")
            invoice = incoming / "invoice.pdf"
            metadata = incoming / "invoice.meta.json"
            invoice.write_bytes(b"new invoice")
            metadata.write_text('{"version": 2}', encoding="utf-8")

            archived = archive_processed_file(invoice, processed)

            self.assertEqual(archived.name, "invoice_1.pdf")
            self.assertEqual(
                (processed / "invoice.meta.json").read_text(encoding="utf-8"),
                '{"version": 1}',
            )
            self.assertEqual(
                (processed / "invoice_1.meta.json").read_text(encoding="utf-8"),
                '{"version": 2}',
            )

    def test_creates_processed_directory_when_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            incoming = root / "incoming"
            incoming.mkdir()
            invoice = incoming / "invoice.jpg"
            invoice.write_bytes(b"image contents")
            processed = root / "archive" / "processed"

            archived = archive_processed_file(invoice, processed)

            self.assertTrue(processed.is_dir())
            self.assertEqual(archived.read_bytes(), b"image contents")

    def test_missing_source_raises_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            with self.assertRaises(FileNotFoundError):
                archive_processed_file(root / "missing.pdf", root / "processed")


if __name__ == "__main__":
    unittest.main()
