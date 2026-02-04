import os
import re
import logging
from pathlib import Path

from django.views.generic import View, ListView, DetailView
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse, FileResponse
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.utils.text import slugify
from django.template.defaultfilters import filesizeformat

from .models import Download, SearchHistory, DownloadLimit
from .forms import VideoDownloadForm

import pytube
from pytube import YouTube
from pytube.exceptions import PytubeError, RegexMatchError
from pytube.innertube import _default_clients

# Configuration des clients YouTube pour éviter les blocages (Fix for HTTP 400 Bad Request)
_default_clients["ANDROID"]["context"]["client"]["clientVersion"] = "19.30.36"
_default_clients["IOS"]["context"]["client"]["clientVersion"] = "19.30.36"
_default_clients["ANDROID_EMBED"]["context"]["client"]["clientVersion"] = "19.30.36"
_default_clients["IOS_EMBED"]["context"]["client"]["clientVersion"] = "19.30.36"
_default_clients["IOS_MUSIC"]["context"]["client"]["clientVersion"] = "7.03.3"
_default_clients["ANDROID_MUSIC"] = _default_clients["ANDROID_CREATOR"]
_default_clients["WEB"]["context"]["client"]["clientVersion"] = "2.20240812.00.00"

# Configuration du logger
logger = logging.getLogger(__name__)

# Taille maximale des fichiers (100 Mo)
MAX_FILE_SIZE = 100 * 1024 * 1024

class HomeView(View):
    """Vue principale pour la page d'accueil."""
    template_name = 'home.html'

    def get(self, request, *args, **kwargs):
        """Affiche la page d'accueil avec le formulaire de téléchargement."""
        form = VideoDownloadForm()
        context = {
            'form': form,
            'title': 'Télécharger des vidéos YouTube',
            'description': 'Téléchargez facilement des vidéos et des musiques depuis YouTube en haute qualité.'
        }
        return render(request, self.template_name, context)

@require_http_methods(["POST"])
def get_video_info(request):
    """Récupère les informations de la vidéo via AJAX."""
    url = request.POST.get('video_url', '').strip()

    if not url:
        return JsonResponse({'success': False, 'error': 'Veuillez entrer une URL valide.'})

    try:
        # Extraire l'ID de la vidéo
        video_id = extract_video_id(url)
        if not video_id:
            return JsonResponse({'success': False, 'error': 'URL YouTube non valide.'})

        # Récupérer les informations de la vidéo avec plus de robustesse
        yt = YouTube(
            f'https://youtube.com/watch?v={video_id}',
            use_oauth=False,
            allow_oauth_cache=True
        )

        # Filtrer les streams
        streams = []

        # Vidéos progressives (vidéo + audio combinés)
        video_streams = yt.streams.filter(progressive=True, file_extension='mp4').order_by('resolution').desc()
        for s in video_streams:
            streams.append({
                'itag': s.itag,
                'resolution': s.resolution,
                'file_size': filesizeformat(s.filesize),
                'url': f"/download-file/?video_id={video_id}&itag={s.itag}&type=video"
            })

        # Audio uniquement
        audio_streams = yt.streams.filter(only_audio=True, file_extension='mp4').order_by('abr').desc()
        if audio_streams:
            s = audio_streams[0]
            streams.append({
                'itag': s.itag,
                'resolution': f'Audio ({s.abr})',
                'file_size': filesizeformat(s.filesize),
                'url': f"/download-file/?video_id={video_id}&itag={s.itag}&type=audio"
            })

        # Enregistrer la recherche si l'utilisateur est connecté
        if request.user.is_authenticated:
            SearchHistory.objects.create(
                user=request.user,
                video_id=video_id,
                title=yt.title,
                thumbnail_url=yt.thumbnail_url,
                duration=yt.length,
                channel=yt.author
            )

        return JsonResponse({
            'success': True,
            'title': yt.title,
            'thumbnail_url': yt.thumbnail_url,
            'duration': f"{yt.length // 60}:{yt.length % 60:02d}",
            'channel': yt.author,
            'streams': streams
        })

    except Exception as e:
        logger.error(f"Erreur get_video_info: {str(e)}")
        # Message d'erreur plus convivial pour les problèmes de connexion/pytube
        error_msg = str(e)
        if "400" in error_msg:
            error_msg = "Erreur de connexion à YouTube (400). Pytube pourrait avoir besoin d'une mise à jour."
        return JsonResponse({'success': False, 'error': error_msg})

def download_file(request):
    """Gère le téléchargement effectif du fichier."""
    video_id = request.GET.get('video_id')
    itag = request.GET.get('itag')
    download_type = request.GET.get('type', 'video')

    if not video_id or not itag:
        messages.error(request, 'Paramètres manquants.')
        return redirect('home')

    try:
        yt = YouTube(f'https://youtube.com/watch?v={video_id}')
        stream = yt.streams.get_by_itag(itag)

        if not stream:
            messages.error(request, 'Flux non trouvé.')
            return redirect('home')

        # Vérifier la taille
        if stream.filesize > MAX_FILE_SIZE:
            messages.error(request, 'Le fichier est trop volumineux.')
            return redirect('home')

        # Dossier de destination
        download_dir = os.path.join(settings.MEDIA_ROOT, 'downloads')
        os.makedirs(download_dir, exist_ok=True)

        # Nom du fichier
        ext = 'mp3' if download_type == 'audio' else 'mp4'
        safe_title = slugify(yt.title)
        filename = f"{safe_title}_{itag}.{ext}"
        file_path = os.path.join(download_dir, filename)

        # Télécharger si n'existe pas
        if not os.path.exists(file_path):
            stream.download(output_path=download_dir, filename=filename)

        # Enregistrer le téléchargement
        if request.user.is_authenticated:
            Download.objects.create(
                user=request.user,
                video_id=video_id,
                title=yt.title,
                download_type=Download.AUDIO if download_type == 'audio' else Download.VIDEO,
                quality=getattr(stream, 'resolution', getattr(stream, 'abr', 'N/A')),
                file_path=file_path,
                file_size=stream.filesize,
                ip_address=request.META.get('REMOTE_ADDR'),
                user_agent=request.META.get('HTTP_USER_AGENT', '')
            )

            # Mettre à jour les limites
            limit, _ = DownloadLimit.objects.get_or_create(user=request.user)
            limit.record_download()

        response = FileResponse(open(file_path, 'rb'), as_attachment=True)
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response

    except Exception as e:
        logger.error(f"Erreur download_file: {str(e)}")
        messages.error(request, f"Erreur: {str(e)}")
        return redirect('home')

def extract_video_id(url):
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
        if download.file_path and os.path.exists(download.file_path):
            try:
                os.remove(download.file_path)
            except OSError:
                pass
        download.delete()
        return JsonResponse({'success': True})
    except Download.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Non trouvé'}, status=404)
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)

def about(request):
    return render(request, 'about.html', {'title': 'À propos'})

def terms(request):
    return render(request, 'terms.html', {'title': 'Conditions d\'utilisation'})

def privacy(request):
    return render(request, 'privacy.html', {'title': 'Confidentialité'})

def register(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Inscription réussie !")
            return redirect('home')
    else:
        form = UserCreationForm()
    return render(request, 'registration/register.html', {'form': form, 'title': 'Inscription'})
