from django.db import models
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.urls import reverse
from django.utils.text import slugify
import uuid

User = get_user_model()


class SearchHistory(models.Model):
    """Modèle pour suivre l'historique des recherches des utilisateurs."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='search_history')
    video_id = models.CharField(max_length=50, help_text="ID de la vidéo YouTube")
    title = models.CharField(max_length=255, help_text="Titre de la vidéo")
    thumbnail_url = models.URLField(max_length=500, blank=True, help_text="URL de la miniature")
    duration = models.PositiveIntegerField(default=0, help_text="Durée en secondes")
    channel = models.CharField(max_length=255, blank=True, help_text="Nom de la chaîne")
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Historique de recherche'
        verbose_name_plural = 'Historique des recherches'
    
    def __str__(self):
        return f"{self.title} - {self.user.username}"
    
    def get_duration_display(self):
        """Retourne la durée formatée en minutes:secondes."""
        minutes = int(self.duration // 60)
        seconds = int(self.duration % 60)
        return f"{minutes}:{seconds:02d}"

class Download(models.Model):
    """Modèle pour suivre les téléchargements effectués."""
    VIDEO = 'video'
    AUDIO = 'audio'
    DOWNLOAD_TYPES = [
        (VIDEO, 'Vidéo'),
        (AUDIO, 'Audio'),
    ]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    video_id = models.CharField(max_length=50, help_text="ID de la vidéo YouTube")
    title = models.CharField(max_length=255, help_text="Titre de la vidéo")
    download_type = models.CharField(
        max_length=10,
        choices=DOWNLOAD_TYPES,
        default=VIDEO,
        help_text="Type de téléchargement"
    )
    quality = models.CharField(max_length=20, blank=True, help_text="Qualité de la vidéo/audio")
    file_path = models.CharField(max_length=512, blank=True, help_text="Chemin du fichier téléchargé")
    file_size = models.PositiveBigIntegerField(default=0, help_text="Taille du fichier en octets")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Téléchargement'
        verbose_name_plural = 'Téléchargements'
    
    def __str__(self):
        return f"{self.title} ({self.get_download_type_display()}) - {self.created_at.strftime('%Y-%m-%d %H:%M')}"
    
    def get_absolute_url(self):
        return reverse('download-detail', kwargs={'pk': self.pk})
    
    def get_file_size_mb(self):
        """Retourne la taille du fichier en mégaoctets."""
        if self.file_size:
            return round(self.file_size / (1024 * 1024), 2)
        return 0
    
    def get_duration_display(self):
        """Retourne la durée formatée en minutes:secondes."""
        if hasattr(self, 'duration_seconds') and self.duration_seconds:
            minutes = int(self.duration_seconds // 60)
            seconds = int(self.duration_seconds % 60)
            return f"{minutes}:{seconds:02d}"
        return "N/A"
    
    def save(self, *args, **kwargs):
        # Générer un slug à partir du titre si nécessaire
        if not self.pk and not self.file_path and self.title:
            filename = f"{slugify(self.title)[:100]}-{uuid.uuid4().hex[:8]}"
            ext = '.mp4' if self.download_type == self.VIDEO else '.mp3'
            self.file_path = f"downloads/{filename}{ext}"
        
        super().save(*args, **kwargs)


class DownloadLimit(models.Model):
    """Modèle pour gérer les limites de téléchargement par utilisateur."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='download_limits')
    daily_limit = models.PositiveIntegerField(default=10, help_text="Nombre maximum de téléchargements par jour")
    monthly_limit = models.PositiveIntegerField(default=100, help_text="Nombre maximum de téléchargements par mois")
    current_daily_count = models.PositiveIntegerField(default=0)
    current_monthly_count = models.PositiveIntegerField(default=0)
    last_reset_date = models.DateField(auto_now_add=True)
    
    def __str__(self):
        return f"Limites de téléchargement pour {self.user.username}"
    
    def reset_counters_if_needed(self):
        """Réinitialise les compteurs si nécessaire."""
        today = timezone.now().date()
        if self.last_reset_date != today:
            self.current_daily_count = 0
            
            # Réinitialiser le compteur mensuel au premier du mois
            if today.month != self.last_reset_date.month or today.year != self.last_reset_date.year:
                self.current_monthly_count = 0
            
            self.last_reset_date = today
            self.save()
    
    def can_download(self):
        """Vérifie si l'utilisateur peut effectuer un nouveau téléchargement."""
        self.reset_counters_if_needed()
        return (
            self.current_daily_count < self.daily_limit and 
            self.current_monthly_count < self.monthly_limit
        )
    
    def record_download(self):
        """Enregistre un nouveau téléchargement."""
        self.reset_counters_if_needed()
        self.current_daily_count += 1
        self.current_monthly_count += 1
        self.save()
