import uuid

from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone

User = get_user_model()


class SearchHistory(models.Model):
    """Historique des vidéos recherchées par un utilisateur."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="search_history"
    )
    video_id = models.CharField(max_length=50, help_text="ID de la vidéo YouTube")
    title = models.CharField(max_length=255, help_text="Titre de la vidéo")
    thumbnail_url = models.URLField(
        max_length=500, blank=True, help_text="URL de la miniature"
    )
    duration = models.PositiveIntegerField(default=0, help_text="Durée en secondes")
    channel = models.CharField(max_length=255, blank=True, help_text="Nom de la chaîne")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="search_user_created_idx")
        ]
        verbose_name = "Historique de recherche"
        verbose_name_plural = "Historique des recherches"

    def __str__(self):
        return f"{self.title} - {self.user.username}"

    def get_duration_display(self):
        minutes, seconds = divmod(self.duration, 60)
        return f"{minutes}:{seconds:02d}"


class Download(models.Model):
    """Historique des téléchargements effectués."""

    VIDEO = "video"
    AUDIO = "audio"
    DOWNLOAD_TYPES = [(VIDEO, "Vidéo"), (AUDIO, "Audio")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    video_id = models.CharField(max_length=50, help_text="ID de la vidéo YouTube")
    title = models.CharField(max_length=255, help_text="Titre de la vidéo")
    download_type = models.CharField(
        max_length=10,
        choices=DOWNLOAD_TYPES,
        default=VIDEO,
        help_text="Type de téléchargement",
    )
    quality = models.CharField(
        max_length=40, blank=True, help_text="Qualité de la vidéo/audio"
    )
    file_path = models.CharField(
        max_length=512,
        blank=True,
        help_text="Chemin relatif au répertoire MEDIA_ROOT",
    )
    file_size = models.PositiveBigIntegerField(
        default=0, help_text="Taille du fichier en octets"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "-created_at"], name="download_user_created_idx"
            ),
            models.Index(fields=["video_id"], name="download_video_id_idx"),
        ]
        verbose_name = "Téléchargement"
        verbose_name_plural = "Téléchargements"

    def __str__(self):
        return f"{self.title} ({self.get_download_type_display()})"

    def get_absolute_url(self):
        return reverse("download-detail", kwargs={"pk": self.pk})

    def get_file_size_mb(self):
        return round(self.file_size / (1024 * 1024), 2) if self.file_size else 0


class DownloadJob(models.Model):
    """Tâche de téléchargement traitée par le worker de base de données."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    STATUS_CHOICES = [
        (PENDING, "En attente"),
        (RUNNING, "En cours"),
        (SUCCEEDED, "Terminée"),
        (FAILED, "Échouée"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="download_jobs"
    )
    download = models.OneToOneField(
        Download,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="job",
    )
    url = models.URLField(max_length=2048)
    format_id = models.CharField(max_length=40, blank=True)
    download_type = models.CharField(max_length=10, choices=Download.DOWNLOAD_TYPES)
    title = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=PENDING)
    file_path = models.CharField(max_length=512, blank=True)
    error_message = models.CharField(max_length=500, blank=True)
    quota_reserved = models.BooleanField(default=False)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["status", "created_at"], name="job_status_created_idx"
            ),
            models.Index(fields=["user", "-created_at"], name="job_user_created_idx"),
        ]

    def __str__(self):
        return f"{self.title or self.url} ({self.get_status_display()})"


class DownloadLimit(models.Model):
    """Compteurs de téléchargement par utilisateur et par période."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="download_limits"
    )
    daily_limit = models.PositiveIntegerField(
        default=10, help_text="Nombre maximum de téléchargements par jour"
    )
    monthly_limit = models.PositiveIntegerField(
        default=100, help_text="Nombre maximum de téléchargements par mois"
    )
    current_daily_count = models.PositiveIntegerField(default=0)
    current_monthly_count = models.PositiveIntegerField(default=0)
    last_reset_date = models.DateField(auto_now_add=True)

    def __str__(self):
        return f"Limites de téléchargement pour {self.user.username}"

    def reset_counters_if_needed(self, *, save=True):
        today = timezone.localdate()
        changed = False
        if self.last_reset_date != today:
            self.current_daily_count = 0
            changed = True
            if (
                today.month != self.last_reset_date.month
                or today.year != self.last_reset_date.year
            ):
                self.current_monthly_count = 0
            self.last_reset_date = today
        if changed and save:
            self.save(
                update_fields=[
                    "current_daily_count",
                    "current_monthly_count",
                    "last_reset_date",
                ]
            )
        return changed

    def can_download(self):
        self.reset_counters_if_needed()
        return (
            self.current_daily_count < self.daily_limit
            and self.current_monthly_count < self.monthly_limit
        )

    def reserve_download(self):
        """Réserve une unité de quota sur une instance déjà verrouillée en transaction."""
        self.reset_counters_if_needed(save=False)
        if (
            self.current_daily_count >= self.daily_limit
            or self.current_monthly_count >= self.monthly_limit
        ):
            return False
        self.current_daily_count += 1
        self.current_monthly_count += 1
        self.save(
            update_fields=[
                "current_daily_count",
                "current_monthly_count",
                "last_reset_date",
            ]
        )
        return True

    def release_download(self):
        """Libère une réservation après un échec avant la création du fichier final."""
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            locked.reset_counters_if_needed(save=False)
            if locked.current_daily_count == 0 or locked.current_monthly_count == 0:
                return False
            locked.current_daily_count -= 1
            locked.current_monthly_count -= 1
            locked.save(
                update_fields=[
                    "current_daily_count",
                    "current_monthly_count",
                    "last_reset_date",
                ]
            )
            self.refresh_from_db()
            return True

    def record_download(self):
        """Compatibilité avec l’ancienne API ; les nouveaux appels utilisent reserve_download."""
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            if not locked.reserve_download():
                return False
            self.refresh_from_db()
            return True
