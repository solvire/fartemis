import hashlib
import logging
import time

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.cache import cache
from django.http import HttpResponse
from django.db.models import QuerySet
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.template.loader import render_to_string
from django.shortcuts import redirect
from django.shortcuts import render
from django.core.mail import send_mail
from django.views.generic import DetailView
from django.views.generic import RedirectView
from django.views.generic import UpdateView

from fartemis.users.models import Article, User
from fartemis.users.forms import ContactForm

logger = logging.getLogger(__name__)


def _client_ip(request):
    real_ip = request.META.get("HTTP_X_REAL_IP", "").strip()
    if real_ip:
        return real_ip
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        if parts:
            return parts[-1]
    return request.META.get("REMOTE_ADDR", "unknown")


def _rate_limit_allows(key, limit, window_seconds):
    try:
        bucket = int(time.time() // window_seconds)
        cache_key = f"contact_rl:{key}:{bucket}"
        if cache.add(cache_key, 1, timeout=window_seconds):
            return True
        count = cache.incr(cache_key)
        if count is None:
            return True
        return count <= limit
    except Exception:
        logger.exception("Contact form rate limit check failed")
        return True


def _contact_rate_limited(ip, email):
    checks = [
        _rate_limit_allows(f"ip:{ip}:burst", 2, 60),
        _rate_limit_allows(f"ip:{ip}:hour", 5, 3600),
        _rate_limit_allows(f"email:{email.lower()}", 3, 3600),
    ]
    return not all(checks)


class UserDetailView(LoginRequiredMixin, DetailView):
    model = User
    slug_field = "id"
    slug_url_kwarg = "id"


user_detail_view = UserDetailView.as_view()


class UserUpdateView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    model = User
    fields = ["name"]
    success_message = _("Information successfully updated")

    def get_success_url(self) -> str:
        assert self.request.user.is_authenticated  # type guard
        return self.request.user.get_absolute_url()

    def get_object(self, queryset: QuerySet | None=None) -> User:
        assert self.request.user.is_authenticated  # type guard
        return self.request.user


user_update_view = UserUpdateView.as_view()


class UserRedirectView(LoginRequiredMixin, RedirectView):
    permanent = False

    def get_redirect_url(self) -> str:
        return reverse("users:detail", kwargs={"pk": self.request.user.pk})


user_redirect_view = UserRedirectView.as_view()


def home_page_view(request):
    """
    Displays the main landing page with the contact form.
    """
    contact_form = ContactForm()
    template_name = 'pages/home.html' # Your main landing page template
    context = {
        'page_title': 'DTAC - Data Solutions',
        'contact_form': contact_form,
    }
    return render(request, template_name, context)

def contact_submit_view(request):
    """
    Handles HTMX POST submission for the contact form.
    Returns a partial HTML snippet.
    """
    partial = 'pages/partials/contact_form_partial.html'

    if request.method != 'POST':
        return HttpResponse("Method not allowed for this HTMX endpoint.", status=405)

    # Honeypot check early, before validation or email work.
    if request.POST.get('thepot'):
        logger.info("Contact form honeypot triggered")
        return render(request, partial, {'form_submitted_successfully': True})

    form = ContactForm(request.POST)
    if not form.is_valid():
        return render(request, partial, {'form': form, 'form_submitted_successfully': False})

    ip = _client_ip(request)
    email = form.cleaned_data['email']
    if _contact_rate_limited(ip, email):
        logger.warning("Contact form rate limited for %s", ip)
        form.add_error(None, "Too many messages were submitted. Please wait a few minutes and try again.")
        return render(request, partial, {'form': form, 'form_submitted_successfully': False})

    first_name = form.cleaned_data['first_name']
    last_name = form.cleaned_data['last_name']
    company = form.cleaned_data.get('company', '')
    project_type_code = form.cleaned_data['project_type']
    message_body = form.cleaned_data['message']

    project_type_display = ""
    for code, name in form.fields['project_type'].choices:
        if code == project_type_code:
            project_type_display = name
            break

    duplicate_key = "contact_dup:" + hashlib.sha256(
        f"{email}|{message_body}".encode("utf-8")
    ).hexdigest()
    try:
        if cache.get(duplicate_key):
            return render(request, partial, {'form_submitted_successfully': True})
    except Exception:
        logger.exception("Contact form duplicate check failed")

    subject = f'New DTAC.io Contact: {first_name} {last_name}'
    email_context = {
        'first_name': first_name,
        'last_name': last_name,
        'email': email,
        'company': company,
        'project_type': project_type_display,
        'message_body': message_body,
    }

    html_message = render_to_string('emails/contact_form.html', email_context)
    plain_message = render_to_string('emails/contact_form.txt', email_context)

    try:
        send_mail(
            subject,
            plain_message,
            settings.EMAIL_DEFAULT_FROM,
            [settings.ADMINS[0][1]],
            html_message=html_message,
            fail_silently=False,
        )
        try:
            cache.set(duplicate_key, 1, timeout=600)
        except Exception:
            logger.exception("Contact form duplicate cache write failed")
        return render(request, partial, {'form_submitted_successfully': True})
    except Exception:
        logger.exception("Error sending contact form email")
        form.add_error(None, "Sorry, there was an error sending your message. Please try again.")
        return render(request, partial, {'form': form, 'form_submitted_successfully': False})


def contact_view(request):
    """
    Renders the dedicated contact page.
    """
    return render(request, "pages/contact.html", {"calendly_url": settings.CALENDLY_URL})


def article_list_view(request):
    """
    Displays a list of all published articles.
    """
    articles = Article.objects.order_by('-published_date')
    return render(request, 'pages/article_list.html', {'articles': articles})

def article_detail_view(request, slug):
    """
    Displays a single article detail.
    """
    article = Article.objects.get(slug=slug)
    return render(request, 'pages/article_detail.html', {'article': article})

