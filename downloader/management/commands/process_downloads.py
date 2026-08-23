import logging
import time
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from downloader.models import Download, DownloadJob
from LiteDL.views import MAX_FILE_SIZE, HomeView

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Traite la file de téléchargements LiteDL."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Traite au maximum un job puis quitte.",
        )

    def handle(self, *args, **options):
        once = options["once"]
        while True:
            self._requeue_stale_jobs()
            job = self._claim_next_job()
            if job is None:
                if once:
                    return
                time.sleep(settings.DOWNLOAD_WORKER_POLL_INTERVAL)
                continue
            self._process(job)
            if once:
                return

    @staticmethod
    def _requeue_stale_jobs():
        threshold = timezone.now() - timedelta(hours=1)
        DownloadJob.objects.filter(
            status=DownloadJob.RUNNING,
            started_at__lt=threshold,
        ).update(
            status=DownloadJob.PENDING,
            started_at=None,
            error_message="Worker interrompu, tâche remise en file.",
        )

    @staticmethod
    def _claim_next_job():
        with transaction.atomic():
            job = (
                DownloadJob.objects.select_for_update()
                .filter(status=DownloadJob.PENDING)
                .order_by("created_at")
                .first()
            )
            if job is None:
                return None
            job.status = DownloadJob.RUNNING
            job.started_at = timezone.now()
            job.save(update_fields=["status", "started_at"])
            return job

    def _process(self, job):
        try:
            info = HomeView._extract_video_info(job.url)
            formats = info.get(
                (
                    "audio_formats"
                    if job.download_type == Download.AUDIO
                    else "video_formats"
                ),
                [],
            )
            allowed_ids = {str(item["format_id"]) for item in formats}
            if job.format_id and job.format_id not in allowed_ids:
                raise ValueError("Le format demandé n'est plus disponible.")

            file_path = HomeView._download_with_ytdlp(
                job.url,
                info,
                job.download_type,
                job.format_id or None,
            )
            file_size = file_path.stat().st_size
            if file_size > MAX_FILE_SIZE:
                file_path.unlink(missing_ok=True)
                raise ValueError(
                    "La taille du fichier dépasse la limite autorisée (100 Mo)."
                )

            with transaction.atomic():
                download = Download.objects.create(
                    user=job.user,
                    video_id=info["id"],
                    title=(info.get("title") or job.title or "Sans titre")[:255],
                    download_type=job.download_type,
                    quality=(
                        "audio 192 kb/s"
                        if job.download_type == Download.AUDIO
                        else "jusqu'à 720p"
                    ),
                    file_path=file_path.relative_to(
                        Path(settings.MEDIA_ROOT)
                    ).as_posix(),
                    file_size=file_size,
                    ip_address=job.ip_address,
                    user_agent=job.user_agent[:1000],
                )
                job.download = download
                job.status = DownloadJob.SUCCEEDED
                job.file_path = download.file_path
                job.quota_reserved = False
                job.finished_at = timezone.now()
                job.save(
                    update_fields=[
                        "download",
                        "status",
                        "file_path",
                        "quota_reserved",
                        "finished_at",
                    ]
                )
        except Exception as exc:
            logger.exception("Échec du job de téléchargement %s", job.pk)
            if job.quota_reserved:
                HomeView._release_download_limit(job.user)
            DownloadJob.objects.filter(pk=job.pk).update(
                status=DownloadJob.FAILED,
                error_message=str(exc)[:500],
                quota_reserved=False,
                finished_at=timezone.now(),
            )
