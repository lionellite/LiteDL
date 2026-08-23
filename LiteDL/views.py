import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods
from django.views.generic import DetailView, ListView, View
from yt_dlp import DownloadError, YoutubeDL

from downloader.models import Download, DownloadJob, DownloadLimit, SearchHistory

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 100 * 1024 * 1024
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = {"youtube.com", "m.youtube.com", "youtu.be"}
DOWNLOAD_TYPES = {Download.VIDEO, Download.AUDIO}


class InvalidYouTubeURL(ValueError):
    """Raised when a URL is not a supported single YouTube video URL."""


class HomeView(View):
    """Affiche les informations d'une vidéo et sert son téléchargement."""

    template_name = "downloader/home.html"

    def get(self, request, *args, **kwargs):
        return render(
            request,
            self.template_name,
            {
                "title": "Télécharger une vidéo",
                "description": "Téléchargez une vidéo YouTube dont vous avez les droits ou l'autorisation.",
            },
        )

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action")
        if action == "fetch":
            return self._handle_fetch(request)
        if action == "download":
            return self._handle_download(request)

        messages.error(request, "Action non valide.")
        return redirect("home")

    def _handle_fetch(self, request):
        url = request.POST.get("url", "").strip()
        try:
            video_id = self._extract_video_id(url)
            info = self._extract_video_info(url)
            context = {
                "title": f"Télécharger : {info['title']}",
                "description": (info.get("description") or "")[:160],
                "video": info,
                "video_id": video_id,
                "source_url": url,
                "duration_display": self._format_duration(info.get("duration")),
            }
            if request.user.is_authenticated:
                self._record_search(request.user, info, video_id)
            return render(request, self.template_name, context)
        except InvalidYouTubeURL as exc:
            messages.error(request, str(exc))
        except DownloadError:
            logger.exception("Erreur yt-dlp pendant la récupération des métadonnées")
            messages.error(
                request, "La vidéo n'est pas disponible ou YouTube a refusé la requête."
            )
        except Exception:
            logger.exception(
                "Erreur inattendue pendant la récupération des métadonnées"
            )
            messages.error(
                request, "Impossible de récupérer les informations de cette vidéo."
            )
        return redirect("home")

    def _handle_download(self, request):
        url = request.POST.get("url", "").strip()
        download_type = request.POST.get("download_type", Download.VIDEO)
        if download_type not in DOWNLOAD_TYPES:
            messages.error(request, "Type de téléchargement non valide.")
            return redirect("home")

        try:
            self._extract_video_id(url)
            info = self._extract_video_info(url)
            format_id = request.POST.get("format_id", "").strip()
            allowed_formats = info.get(
                "audio_formats" if download_type == Download.AUDIO else "video_formats",
                [],
            )
            available_format_ids = {str(item["format_id"]) for item in allowed_formats}
            if format_id and format_id not in available_format_ids:
                raise ValueError(
                    "Le format demandé n'est pas disponible pour ce type de téléchargement."
                )
            if settings.ASYNC_DOWNLOADS and not request.user.is_authenticated:
                messages.error(
                    request,
                    "Le téléchargement en arrière-plan nécessite une connexion.",
                )
                return redirect("login")
            reservation = False
            if request.user.is_authenticated:
                reservation = self._check_download_limits(request.user)
                if not reservation:
                    messages.error(
                        request, "Vous avez atteint votre limite de téléchargement."
                    )
                    return redirect("home")
            try:
                if settings.ASYNC_DOWNLOADS:
                    job = DownloadJob.objects.create(
                        user=request.user,
                        url=url,
                        format_id=format_id,
                        download_type=download_type,
                        title=info.get("title", "")[:255],
                        quota_reserved=bool(reservation),
                        ip_address=request.META.get("REMOTE_ADDR"),
                        user_agent=request.META.get("HTTP_USER_AGENT", "")[:1000],
                    )
                    return redirect("download-job-status", pk=job.pk)

                file_path = self._download_with_ytdlp(
                    url, info, download_type, format_id or None
                )
                file_size = file_path.stat().st_size
                if file_size > MAX_FILE_SIZE:
                    file_path.unlink(missing_ok=True)
                    raise ValueError(
                        "La taille du fichier dépasse la limite autorisée (100 Mo)."
                    )
            except Exception:
                if reservation:
                    self._release_download_limit(request.user)
                raise

            if request.user.is_authenticated:
                self._record_download(
                    request.user, info, download_type, file_path, file_size, request
                )

            return FileResponse(
                file_path.open("rb"),
                as_attachment=True,
                filename=file_path.name,
                content_type="application/octet-stream",
            )
        except InvalidYouTubeURL as exc:
            messages.error(request, str(exc))
        except DownloadError:
            logger.exception("Erreur yt-dlp pendant le téléchargement")
            messages.error(
                request,
                "Le téléchargement a échoué. Vérifiez que la vidéo est disponible.",
            )
        except (OSError, ValueError) as exc:
            logger.exception("Erreur locale pendant le téléchargement")
            messages.error(request, str(exc))
        except Exception:
            logger.exception("Erreur inattendue pendant le téléchargement")
            messages.error(
                request, "Une erreur inattendue est survenue pendant le téléchargement."
            )
        return redirect("home")

    @staticmethod
    def _extract_video_id(url):
        """Retourne l'identifiant d'une vidéo YouTube, sans accepter d'autre domaine."""
        if not url or len(url) > 2048:
            raise InvalidYouTubeURL("Veuillez fournir une URL YouTube valide.")

        parsed = urlparse(url)
        hostname = (parsed.hostname or "").lower().removeprefix("www.")
        if parsed.scheme not in {"http", "https"} or hostname not in YOUTUBE_HOSTS:
            raise InvalidYouTubeURL("Seules les URL YouTube sont acceptées.")

        video_id = None
        if hostname == "youtu.be":
            video_id = parsed.path.strip("/").split("/")[0]
        elif parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        else:
            match = re.match(r"^/(?:shorts|embed|v)/([^/?#]+)", parsed.path)
            if match:
                video_id = match.group(1)

        if not video_id or not VIDEO_ID_RE.fullmatch(video_id):
            raise InvalidYouTubeURL(
                "L'URL ne contient pas un identifiant de vidéo YouTube valide."
            )
        return video_id

    @classmethod
    def _extract_video_info(cls, url):
        video_id = cls._extract_video_id(url)
        canonical_url = f"https://www.youtube.com/watch?v={video_id}"
        options = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
        }
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(canonical_url, download=False)
        if not info or info.get("_type") == "playlist":
            raise DownloadError("La ressource demandée n'est pas une vidéo unique.")

        def format_summary(item):
            return {
                "format_id": str(item.get("format_id", "")),
                "ext": item.get("ext", ""),
                "resolution": item.get("resolution")
                or item.get("format_note")
                or "audio",
                "height": item.get("height") or 0,
                "fps": item.get("fps") or 0,
                "filesize": item.get("filesize") or item.get("filesize_approx") or 0,
                "abr": item.get("abr") or 0,
            }

        formats = info.get("formats", [])
        return {
            "id": info.get("id", video_id),
            "title": info.get("title") or "Sans titre",
            "description": info.get("description") or "",
            "thumbnail": info.get("thumbnail") or "",
            "duration": info.get("duration") or 0,
            "uploader": info.get("uploader") or info.get("channel") or "",
            "video_formats": sorted(
                [
                    format_summary(item)
                    for item in formats
                    if item.get("vcodec") not in (None, "none")
                ],
                key=lambda item: (item["height"], item["filesize"]),
                reverse=True,
            ),
            "audio_formats": sorted(
                [
                    format_summary(item)
                    for item in formats
                    if item.get("vcodec") == "none"
                    and item.get("acodec") not in (None, "none")
                ],
                key=lambda item: (item["abr"], item["filesize"]),
                reverse=True,
            ),
        }

    @staticmethod
    def _download_with_ytdlp(url, info, download_type, format_id=None):
        output_dir = Path(settings.MEDIA_ROOT) / "downloads"
        output_dir.mkdir(parents=True, exist_ok=True)
        video_id = info["id"]
        title = slugify(info.get("title") or "video")[:80] or "video"
        output_stem = f"{title}-{video_id}"
        output_template = str(output_dir / f"{output_stem}.%(ext)s")

        options = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "restrictfilenames": True,
            "max_filesize": MAX_FILE_SIZE,
            "outtmpl": output_template,
            "overwrites": False,
        }
        ffmpeg_location = getattr(settings, "FFMPEG_LOCATION", "")
        if ffmpeg_location:
            options["ffmpeg_location"] = ffmpeg_location
        if download_type == Download.AUDIO:
            options.update(
                {
                    "format": (
                        f"{format_id}/bestaudio/best" if format_id else "bestaudio/best"
                    ),
                    "postprocessors": [
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": "mp3",
                            "preferredquality": "192",
                        }
                    ],
                }
            )
        else:
            options.update(
                {
                    "format": (
                        f"{format_id}+bestaudio/{format_id}/best"
                        if format_id
                        else "bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]/best[ext=mp4][height<=720]/best"
                    ),
                    "merge_output_format": "mp4",
                }
            )

        with YoutubeDL(options) as ydl:
            ydl.download([url])

        candidates = [
            path
            for path in output_dir.glob(f"{output_stem}.*")
            if path.is_file() and not path.name.endswith((".part", ".ytdl"))
        ]
        if not candidates:
            raise DownloadError("yt-dlp n'a produit aucun fichier.")
        return max(candidates, key=lambda path: path.stat().st_mtime)

    @staticmethod
    def _format_duration(seconds):
        if not seconds:
            return "Durée inconnue"
        minutes, remaining_seconds = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{remaining_seconds:02d}"
        return f"{minutes}:{remaining_seconds:02d}"

    @staticmethod
    def _record_search(user, info, video_id):
        SearchHistory.objects.create(
            user=user,
            video_id=video_id,
            title=(info.get("title") or "Sans titre")[:255],
            thumbnail_url=info.get("thumbnail") or "",
            duration=max(int(info.get("duration") or 0), 0),
            channel=(info.get("uploader") or info.get("channel") or "")[:255],
        )

    @staticmethod
    def _record_download(user, info, download_type, file_path, file_size, request):
        relative_path = file_path.relative_to(Path(settings.MEDIA_ROOT)).as_posix()
        Download.objects.create(
            user=user,
            video_id=info["id"],
            title=(info.get("title") or "Sans titre")[:255],
            download_type=download_type,
            quality=(
                "audio 192 kb/s" if download_type == Download.AUDIO else "jusqu'à 720p"
            ),
            file_path=relative_path,
            file_size=file_size,
            ip_address=request.META.get("REMOTE_ADDR"),
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:1000],
        )

    @staticmethod
    def _check_download_limits(user):
        with transaction.atomic():
            limit, _ = DownloadLimit.objects.select_for_update().get_or_create(
                user=user
            )
            return limit.reserve_download()

    @staticmethod
    def _release_download_limit(user):
        try:
            limit = DownloadLimit.objects.get(user=user)
        except DownloadLimit.DoesNotExist:
            return False
        return limit.release_download()


@method_decorator(login_required, name="dispatch")
class DownloadJobStatusView(DetailView):
    model = DownloadJob
    template_name = "downloader/job_status.html"
    context_object_name = "job"

    def get_queryset(self):
        return DownloadJob.objects.filter(user=self.request.user)


@login_required
def serve_download(request, pk):
    download = get_object_or_404(Download, pk=pk, user=request.user)
    media_root = Path(settings.MEDIA_ROOT).resolve()
    file_path = (media_root / download.file_path).resolve()
    if media_root == file_path or media_root not in file_path.parents:
        logger.warning(
            "Chemin de fichier refusé pour le téléchargement %s", download.pk
        )
        raise Http404("Fichier invalide")
    if not file_path.is_file():
        raise Http404("Fichier indisponible")
    return FileResponse(
        file_path.open("rb"),
        as_attachment=True,
        filename=file_path.name,
        content_type="application/octet-stream",
    )


class DownloadHistoryView(ListView):
    model = Download
    template_name = "downloader/history.html"
    context_object_name = "downloads"
    paginate_by = 20

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get_queryset(self):
        return Download.objects.filter(user=self.request.user).order_by("-created_at")


class DownloadDetailView(DetailView):
    model = Download
    template_name = "downloader/download_detail.html"
    context_object_name = "download"

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get_queryset(self):
        return Download.objects.filter(user=self.request.user)


@require_http_methods(["POST"])
@login_required
def delete_download(request, pk):
    """Supprime un téléchargement de l'historique et son fichier associé."""
    download = get_object_or_404(Download, pk=pk, user=request.user)
    if download.file_path:
        media_root = Path(settings.MEDIA_ROOT).resolve()
        file_path = (media_root / download.file_path).resolve()
        if media_root == file_path or media_root not in file_path.parents:
            logger.warning(
                "Chemin de fichier refusé pour le téléchargement %s", download.pk
            )
            return JsonResponse(
                {"success": False, "error": "Chemin de fichier invalide"}, status=400
            )
        try:
            file_path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Impossible de supprimer le fichier %s", file_path)

    download.delete()
    return JsonResponse({"success": True})


def about(request):
    return render(request, "about.html", {"title": "À propos de LiteDL"})


def terms(request):
    return render(request, "terms.html", {"title": "Conditions d'utilisation"})


def privacy(request):
    return render(request, "privacy.html", {"title": "Politique de confidentialité"})
