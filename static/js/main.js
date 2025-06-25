/**
 * LiteDL - Main JavaScript
 * Gère les interactions utilisateur côté client
 */

document.addEventListener('DOMContentLoaded', function() {
    // Activer les tooltips Bootstrap
    var tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    var tooltipList = tooltipTriggerList.map(function (tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });

    // Gestion des messages flash
    setTimeout(function() {
        var alerts = document.querySelectorAll('.alert');
        alerts.forEach(function(alert) {
            var fadeAlert = new bootstrap.Alert(alert);
            setTimeout(function() {
                fadeAlert.close();
            }, 5000);
        });
    }, 3000);

    // Gestion du formulaire de recherche
    var searchForm = document.getElementById('search-form');
    if (searchForm) {
        searchForm.addEventListener('submit', function(e) {
            var query = document.getElementById('search-query').value.trim();
            if (query === '') {
                e.preventDefault();
                return false;
            }
        });
    }

    // Gestion du téléchargement de vidéos
    var downloadForm = document.getElementById('download-form');
    if (downloadForm) {
        downloadForm.addEventListener('submit', function(e) {
            var urlInput = document.getElementById('id_video_url');
            if (urlInput && urlInput.value.trim() === '') {
                e.preventDefault();
                showAlert('Veuillez entrer une URL YouTube valide', 'warning');
                return false;
            }
            
            // Afficher l'indicateur de chargement
            var submitButton = this.querySelector('button[type="submit"]');
            if (submitButton) {
                submitButton.disabled = true;
                submitButton.innerHTML = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Traitement...';
            }
        });
    }

    // Fonction pour afficher une alerte
    window.showAlert = function(message, type = 'info') {
        var alertDiv = document.createElement('div');
        alertDiv.className = `alert alert-${type} alert-dismissible fade show`;
        alertDiv.role = 'alert';
        alertDiv.innerHTML = `
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Fermer"></button>
        `;
        
        var container = document.querySelector('.container:first-of-type') || document.body;
        container.insertBefore(alertDiv, container.firstChild);
        
        // Fermer automatiquement après 5 secondes
        setTimeout(function() {
            var bsAlert = new bootstrap.Alert(alertDiv);
            bsAlert.close();
        }, 5000);
    };

    // Gestion du menu mobile
    var navbarToggler = document.querySelector('.navbar-toggler');
    if (navbarToggler) {
        navbarToggler.addEventListener('click', function() {
            document.body.classList.toggle('mobile-menu-open');
        });
    }

    // Fermer le menu mobile lors du clic sur un lien
    var navLinks = document.querySelectorAll('.nav-link');
    navLinks.forEach(function(link) {
        link.addEventListener('click', function() {
            if (window.innerWidth <= 991) {
                var bsCollapse = new bootstrap.Collapse(document.getElementById('navbarNav'), {toggle: false});
                bsCollapse.hide();
                document.body.classList.remove('mobile-menu-open');
            }
        });
    });

    // Mise à jour dynamique du compteur de caractères pour les zones de texte
    var textareas = document.querySelectorAll('textarea[data-max-length]');
    textareas.forEach(function(textarea) {
        var maxLength = parseInt(textarea.getAttribute('data-max-length'));
        var counter = document.createElement('div');
        counter.className = 'form-text text-end text-muted small';
        counter.textContent = '0/' + maxLength + ' caractères';
        
        textarea.parentNode.insertBefore(counter, textarea.nextSibling);
        
        textarea.addEventListener('input', function() {
            var currentLength = this.value.length;
            counter.textContent = currentLength + '/' + maxLength + ' caractères';
            
            if (currentLength > maxLength) {
                counter.classList.add('text-danger');
                this.classList.add('is-invalid');
            } else {
                counter.classList.remove('text-danger');
                this.classList.remove('is-invalid');
            }
        });
    });

    // Initialisation des sélecteurs de date
    var datePickers = document.querySelectorAll('.datepicker');
    if (datePickers.length > 0 && typeof flatpickr !== 'undefined') {
        flatpickr('.datepicker', {
            dateFormat: 'Y-m-d',
            allowInput: true
        });
    }

    // Gestion des onglets avec stockage de l'état
    var tabEls = document.querySelectorAll('button[data-bs-toggle="tab"]');
    tabEls.forEach(function(tabEl) {
        tabEl.addEventListener('click', function(event) {
            var tabId = event.target.getAttribute('data-bs-target') || event.target.getAttribute('href');
            localStorage.setItem('lastTab', tabId);
        });
    });

    // Restaurer l'onglet actif
    var lastTab = localStorage.getItem('lastTab');
    if (lastTab) {
        var tab = document.querySelector(`[data-bs-target="${lastTab}"], [href="${lastTab}"]`);
        if (tab) {
            var tabInstance = new bootstrap.Tab(tab);
            tabInstance.show();
        }
    }

    // Gestion des modaux
    var modals = document.querySelectorAll('.modal');
    modals.forEach(function(modalEl) {
        modalEl.addEventListener('hidden.bs.modal', function() {
            var form = this.querySelector('form');
            if (form) {
                form.reset();
                // Réinitialiser les erreurs de validation
                var errorElements = form.querySelectorAll('.is-invalid, .invalid-feedback');
                errorElements.forEach(function(el) {
                    el.classList.remove('is-invalid', 'invalid-feedback');
                });
            }
        });
    });

    // Gestion des formulaires AJAX
    var ajaxForms = document.querySelectorAll('.ajax-form');
    ajaxForms.forEach(function(form) {
        form.addEventListener('submit', function(e) {
            e.preventDefault();
            
            var submitButton = this.querySelector('button[type="submit"]');
            var originalButtonText = submitButton ? submitButton.innerHTML : '';
            
            // Afficher l'indicateur de chargement
            if (submitButton) {
                submitButton.disabled = true;
                submitButton.innerHTML = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> Traitement...';
            }
            
            // Envoyer la requête AJAX
            fetch(this.action, {
                method: this.method,
                body: new FormData(this),
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    if (data.redirect) {
                        window.location.href = data.redirect;
                    } else if (data.message) {
                        showAlert(data.message, 'success');
                        // Recharger la page après 1,5 seconde
                        setTimeout(() => {
                            window.location.reload();
                        }, 1500);
                    }
                } else {
                    // Afficher les erreurs de validation
                    if (data.errors) {
                        Object.keys(data.errors).forEach(field => {
                            const input = form.querySelector(`[name="${field}"]`);
                            if (input) {
                                input.classList.add('is-invalid');
                                let errorDiv = input.nextElementSibling;
                                
                                if (!errorDiv || !errorDiv.classList.contains('invalid-feedback')) {
                                    errorDiv = document.createElement('div');
                                    errorDiv.className = 'invalid-feedback';
                                    input.parentNode.insertBefore(errorDiv, input.nextSibling);
                                }
                                
                                errorDiv.textContent = data.errors[field][0];
                            }
                        });
                    } else if (data.message) {
                        showAlert(data.message, 'danger');
                    }
                }
            })
            .catch(error => {
                console.error('Erreur:', error);
                showAlert('Une erreur est survenue. Veuillez réessayer.', 'danger');
            })
            .finally(() => {
                // Réactiver le bouton
                if (submitButton) {
                    submitButton.disabled = false;
                    submitButton.innerHTML = originalButtonText;
                }
            });
        });
    });
});
