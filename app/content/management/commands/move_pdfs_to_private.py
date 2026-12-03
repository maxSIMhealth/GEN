"""
One-off migration of existing PdfFile objects from the public media prefix to the
private media prefix, after PdfFile.file was switched to PrivateMediaStorage.

Run once per instance, right after deploying the change:

    python manage.py move_pdfs_to_private --dry-run
    python manage.py move_pdfs_to_private
    python manage.py move_pdfs_to_private --delete-public   # once verified

Safe to re-run: files already present in private storage are skipped.
"""

from content.models import PdfFile

from django.core.management.base import BaseCommand
from GEN.storage_backends import MediaStorage, PrivateMediaStorage


class Command(BaseCommand):
    help = "Copy existing PDF files from public to private media storage."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Only report what would be copied.",
        )
        parser.add_argument(
            "--delete-public",
            action="store_true",
            help="Delete the public copy once the private copy exists.",
        )

    def handle(self, *args, dry_run=False, delete_public=False, **options):
        public = MediaStorage()
        private = PrivateMediaStorage()
        copied = skipped = missing = deleted = 0

        for pdf in PdfFile.objects.exclude(file="").order_by("pk"):
            name = pdf.file.name

            if private.exists(name):
                skipped += 1
            elif not public.exists(name):
                missing += 1
                self.stderr.write(f"[missing] PdfFile {pdf.pk}: {name}")
                continue
            elif dry_run:
                copied += 1
                self.stdout.write(f"[would copy] PdfFile {pdf.pk}: {name}")
            else:
                with public.open(name, "rb") as fh:
                    saved_name = private.save(name, fh)
                if saved_name != name:
                    pdf.file.name = saved_name
                    pdf.save(update_fields=["file"])
                copied += 1
                self.stdout.write(f"[copied] PdfFile {pdf.pk}: {saved_name}")

            if delete_public and not dry_run and public.exists(name):
                public.delete(name)
                deleted += 1

        verb = "would copy" if dry_run else "copied"
        self.stdout.write(
            self.style.SUCCESS(
                f"{verb}: {copied}, already private: {skipped}, "
                f"missing: {missing}, public copies deleted: {deleted}"
            )
        )
