from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import UserCreationForm
from django.urls import include, path, reverse_lazy
from django.views.generic.edit import CreateView

from .views import HomeView, about, privacy, terms

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", HomeView.as_view(), name="home"),
    path("about/", about, name="about"),
    path("terms/", terms, name="terms"),
    path("privacy/", privacy, name="privacy"),
    path("", include("downloader.urls")),
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="registration/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "register/",
        CreateView.as_view(
            form_class=UserCreationForm,
            template_name="registration/register.html",
            success_url=reverse_lazy("login"),
        ),
        name="register",
    ),
]
