import os
import re
import logging
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from django.views.generic import View, ListView, DetailView
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse, Http404, FileResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.utils import timezone
from django.db.models import Q
from downloader.models import Download, SearchHistory, DownloadLimit

import pytube
from pytube import YouTube
from pytube.exceptions import PytubeError, RegexMatchError
from pytube.innertube import _default_clients

# Configuration des clients YouTube pour éviter les blocages
_default_clients["ANDROID"]["context"]["client"]["clientVersion"] = "19.08.35"
_default_clients["IOS"]["context"]["client"]["clientVersion"] = "19.08.35"
_default_clients["ANDROID_EMBED"]["context"]["client"]["clientVersion"] = "19.08.35"
_default_clients["IOS_EMBED"]["context"]["client"]["clientVersion"] = "19.08.35"
_default_clients["IOS_MUSIC"]["context"]["client"]["clientVersion"] = "6.41"
_default_clients["ANDROID_MUSIC"] = _default_clients["ANDROID_CREATOR"]

# Configuration du logger
logger = logging.getLogger(__name__)

# Taille maximale des fichiers (100 Mo)
MAX_FILE_SIZE = 100 * 1024 * 1024

class HomeView(View):
    """Vue principale pour la page d'accueil et le téléchargement de vidéos."""
    template_name = 'downloader/home.html'
    
    def get(self, request, *args, **kwargs):
        """Affiche la page d'accueil avec le formulaire de téléchargement."""
        context = {
            'title': 'Télécharger des vidéos YouTube',
            'description': 'Téléchargez facilement des vidéos et des musiques depuis YouTube en haute qualité.'
        }
        return render(request, self.template_name, context)
    
    def post(self, request, *args, **kwargs):
        """Traite le formulaire de téléchargement."""
        action = request.POST.get('action')
        
        if action == 'fetch':
            return self._handle_fetch(request)
        elif action == 'download':
            return self._handle_download(request)
        
        messages.error(request, 'Action non valide.')
        return redirect('home')
    
    def _handle_fetch(self, request):
        """Récupère les informations de la vidéo à partir de l'URL."""
        url = request.POST.get('url', '').strip()
        
        if not url:
            messages.error(request, 'Veuillez entrer une URL valide.')
            return redirect('home')
        
        try:
            # Valider l'URL YouTube
            video_id = self._extract_video_id(url)
            if not video_id:
                raise ValueError("URL YouTube non valide")
                
            # Récupérer les informations de la vidéo
            yt = YouTube(f'https://youtube.com/watch?v={video_id}')
            
            # Filtrer les streams disponibles
            video_streams = yt.streams.filter(
                progressive=True,
                file_extension='mp4'
            ).order_by('resolution').desc()
            
            audio_streams = yt.streams.filter(
                only_audio=True,
                file_extension='mp4'
            ).order_by('abr').desc()
            
            # Préparer le contexte
            context = {
                'video': yt,
                'video_id': video_id,
                'video_streams': video_streams,
                'audio_streams': audio_streams,
                'title': f'Télécharger : {yt.title}',
                'description': yt.description[:160] if yt.description else ''
            }
            
            # Enregistrer la recherche dans l'historique si l'utilisateur est connecté
            if request.user.is_authenticated:
                self._record_search(request.user, yt, video_id)
            
            return render(request, self.template_name, context)
            
        except Exception as e:
            logger.error(f"Erreur lors de la récupération de la vidéo: {str(e)}")
            messages.error(request, f"Impossible de récupérer la vidéo: {str(e)}")
            return redirect('home')
    
    def _handle_download(self, request):
        """Gère le téléchargement de la vidéo."""
        video_id = request.POST.get('video_id')
        stream_id = request.POST.get('stream_id')
        
        if not video_id or not stream_id:
            messages.error(request, 'Paramètres de téléchargement manquants.')
            return redirect('home')
        
        try:
            # Vérifier les limites de téléchargement si l'utilisateur est connecté
            if request.user.is_authenticated:
                if not self._check_download_limits(request.user):
                    messages.error(request, 'Vous avez atteint votre limite de téléchargement pour aujourd\'hui.')
                    return redirect('home')
            
            # Récupérer le stream spécifique
            yt = YouTube(f'https://youtube.com/watch?v={video_id}')
            stream = yt.streams.get_by_itag(stream_id)
            
            if not stream:
                raise ValueError("Format de téléchargement non disponible")
            
            # Vérifier la taille du fichier
            file_size = stream.filesize
            if file_size > MAX_FILE_SIZE:
                raise ValueError("La taille du fichier dépasse la limite autorisée (100 Mo)")
            
            # Créer le dossier de téléchargement s'il n'existe pas
            download_dir = os.path.join(settings.MEDIA_ROOT, 'downloads')
            os.makedirs(download_dir, exist_ok=True)
            
            # Télécharger le fichier
            filename = f"{slugify(yt.title)}_{stream.resolution if hasattr(stream, 'resolution') else 'audio'}.{stream.subtype}"
            file_path = os.path.join(download_dir, filename)
            
            # Vérifier si le fichier existe déjà pour éviter de le retélécharger
            if not os.path.exists(file_path):
                stream.download(output_path=download_dir, filename=filename)
            
            # Enregistrer le téléchargement dans l'historique si l'utilisateur est connecté
            if request.user.is_authenticated:
                self._record_download(request.user, yt, stream, file_path, file_size)
            
            # Renvoyer le fichier en téléchargement
            response = FileResponse(open(file_path, 'rb'), as_attachment=True)
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
            
        except Exception as e:
            logger.error(f"Erreur lors du téléchargement: {str(e)}")
            messages.error(request, f"Erreur lors du téléchargement: {str(e)}")
            return redirect('home')
    
    def _extract_video_id(self, url):
        """Extrait l'ID de la vidéo à partir d'une URL YouTube."""
        patterns = [
            r'(?:youtube\.com\/(?:[^\/]+\/.+\/|(?:v|e(?:mbed)?)\/|.*[?&]v=)|youtu\.be\/)([^"&?\/\s]{11})',
            r'youtube\.com\/shorts\/([^\/\?&]+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None
    
    def _record_search(self, user, yt, video_id):
        """Enregistre une recherche dans l'historique de l'utilisateur."""
        from .models import SearchHistory
        
        SearchHistory.objects.create(
            user=user,
            video_id=video_id,
            title=yt.title,
            thumbnail_url=yt.thumbnail_url,
            duration=yt.length,
            channel=yt.author
        )
    
    def _record_download(self, user, yt, stream, file_path, file_size):
        """Enregistre un téléchargement dans l'historique de l'utilisateur."""
        from .models import Download, DownloadLimit
        
        # Créer l'entrée de téléchargement
        download = Download.objects.create(
            user=user,
            video_id=yt.video_id,
            title=yt.title,
            download_type=Download.VIDEO if hasattr(stream, 'resolution') else Download.AUDIO,
            quality=getattr(stream, 'resolution', getattr(stream, 'abr', 'N/A')),
            file_path=file_path,
            file_size=file_size,
            ip_address=self.request.META.get('REMOTE_ADDR'),
            user_agent=self.request.META.get('HTTP_USER_AGENT', '')
        )
        
        # Mettre à jour le compteur de téléchargements
        download_limit, created = DownloadLimit.objects.get_or_create(user=user)
        download_limit.record_download()
    
    def _check_download_limits(self, user):
        """Vérifie si l'utilisateur peut effectuer un nouveau téléchargement."""
        from .models import DownloadLimit
        
        download_limit, created = DownloadLimit.objects.get_or_create(user=user)
        return download_limit.can_download()


class DownloadHistoryView(ListView):
    """Affiche l'historique des téléchargements de l'utilisateur."""
    model = Download
    template_name = 'downloader/history.html'
    context_object_name = 'downloads'
    paginate_by = 20
    
    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)
    
    def get_queryset(self):
        return Download.objects.filter(user=self.request.user).order_by('-created_at')


class DownloadDetailView(DetailView):
    """Affiche les détails d'un téléchargement spécifique."""
    model = Download
    template_name = 'downloader/download_detail.html'
    context_object_name = 'download'
    
    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)
    
    def get_queryset(self):
        return Download.objects.filter(user=self.request.user)


@require_http_methods(["POST"])
def delete_download(request, pk):
    """Supprime un téléchargement de l'historique."""
    if not request.user.is_authenticated:
        return JsonResponse({'success': False, 'error': 'Non authentifié'}, status=403)
    
    try:
        download = Download.objects.get(pk=pk, user=request.user)
        
        # Supprimer le fichier s'il existe
        if download.file_path and os.path.exists(download.file_path):
            try:
                os.remove(download.file_path)
            except OSError as e:
                logger.error(f"Erreur lors de la suppression du fichier {download.file_path}: {str(e)}")
        
        # Supprimer l'entrée de la base de données
        download.delete()
        
        return JsonResponse({'success': True})
    
    except Download.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Téléchargement non trouvé'}, status=404)
    except Exception as e:
        logger.error(f"Erreur lors de la suppression du téléchargement: {str(e)}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


def about(request):
    """Page À propos."""
    context = {
        'title': 'À propos de LiteDL',
        'description': 'Découvrez LiteDL, le service de téléchargement de vidéos YouTube simple et rapide.'
    }
    return render(request, 'downloader/about.html', context)


def terms(request):
    """Page des conditions d'utilisation."""
    context = {
        'title': 'Conditions d\'utilisation',
        'description': 'Conditions générales d\'utilisation du service LiteDL.'
    }
    return render(request, 'downloader/terms.html', context)


def privacy(request):
    """Page de politique de confidentialité."""
    context = {
        'title': 'Politique de confidentialité',
        'description': 'Comment nous protégeons vos données personnelles sur LiteDL.'
    }
    return render(request, 'downloader/privacy.html', context)