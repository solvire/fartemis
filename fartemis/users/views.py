import hashlib
import io
import logging
import secrets
import time

import qrcode
from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import DatabaseError
from django.db import transaction
from django.db.models import QuerySet
from django.http import Http404
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.generic import DetailView
from django.views.generic import RedirectView
from django.views.generic import TemplateView
from django.views.generic import UpdateView
from qrcode.image.svg import SvgPathImage

from fartemis.users import stalwart
from fartemis.users.forms import AddEmailForm
from fartemis.users.forms import ContactForm
from fartemis.users.forms import UserProfileForm
from fartemis.users.forms import validate_username
from fartemis.users.mailcrypto import decrypt_password
from fartemis.users.mailcrypto import encrypt_password
from fartemis.users.models import Article
from fartemis.users.models import MemberMailbox
from fartemis.users.models import User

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


user_detail_view = UserDetailView.as_view()


class UserUpdateView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    model = User
    fields = ["first_name", "last_name"]
    success_message = _("Information successfully updated")

    def get_success_url(self) -> str:
        assert self.request.user.is_authenticated  # type guard
        return self.request.user.get_absolute_url()

    def get_object(self, queryset: QuerySet | None=None) -> User:
        assert self.request.user.is_authenticated  # type guard
        return self.request.user


user_update_view = UserUpdateView.as_view()


class UserProfileView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    model = User
    form_class = UserProfileForm
    template_name = "users/account/profile.html"
    success_message = _("Profile updated")

    def get_object(self, queryset: QuerySet | None=None) -> User:
        assert self.request.user.is_authenticated  # type guard
        return self.request.user

    def get_success_url(self) -> str:
        return reverse("users:profile")


user_profile_view = UserProfileView.as_view()


def _mail_client_context():
    return {
        "domain": settings.STALWART_DOMAIN,
        "imap_host": settings.MAIL_IMAP_HOST,
        "imap_port": settings.MAIL_IMAP_PORT,
        "smtp_host": settings.MAIL_SMTP_HOST,
        "smtp_port": settings.MAIL_SMTP_PORT,
    }


class AccountEmailView(LoginRequiredMixin, TemplateView):
    template_name = "users/account/emails.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["email_addresses"] = self.request.user.emailaddress_set.order_by(
            "-primary", "-verified", "email",
        )
        return context


account_emails_view = AccountEmailView.as_view()


class AccountMailboxView(LoginRequiredMixin, TemplateView):
    template_name = "users/account/mailbox.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        mailbox = self.request.user.mailboxes.first()
        context["mailbox"] = mailbox
        context["mailbox_password"] = (
            decrypt_password(mailbox.password_encrypted) if mailbox else ""
        )
        context["mail_client"] = _mail_client_context()
        return context

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        response["Cache-Control"] = "no-store"
        return response


account_mailbox_view = AccountMailboxView.as_view()


class AccountSecurityView(LoginRequiredMixin, TemplateView):
    template_name = "users/account/security.html"


account_security_view = AccountSecurityView.as_view()


class MailboxClaimView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        user = request.user
        if user.mailboxes.exists():
            messages.error(request, _("You already have a dtac.io mailbox."))
            return redirect("users:profile")

        username = (user.username or "").strip().lower()
        if validate_username(username):
            messages.error(
                request,
                _("Set a valid username first, then claim your dtac.io address."),
            )
            return redirect("users:profile")

        address = f"{username}@{settings.STALWART_DOMAIN}"
        if MemberMailbox.objects.filter(address__iexact=address).exists():
            messages.error(request, _("That address is already taken."))
            return redirect("users:profile")

        password = secrets.token_urlsafe(15)
        display_name = user.get_full_name().strip() or (user.username or "")
        try:
            principal_id = stalwart.create_mailbox(
                username, password, address, display_name=display_name,
            )
        except stalwart.StalwartError as exc:
            logger.exception("Mailbox provisioning failed for %s", address)
            if getattr(exc, "code", None) == "fieldAlreadyExists":
                messages.error(
                    request,
                    _(
                        "That address already exists on the mail server. "
                        "Ask an admin to release it.",
                    ),
                )
            else:
                messages.error(
                    request,
                    _(
                        "Could not provision the mailbox right now. "
                        "Please try again later.",
                    ),
                )
            return redirect("users:profile")

        try:
            with transaction.atomic():
                MemberMailbox.objects.create(
                    user=user,
                    address=address,
                    local_part=username,
                    stalwart_id=principal_id,
                    password_encrypted=encrypt_password(password),
                    provisioned_at=timezone.now(),
                )
        except DatabaseError:
            logger.exception("Failed to store mailbox row for %s", address)
            try:
                stalwart.delete_mailbox(principal_id)
            except stalwart.StalwartError:
                logger.exception("Failed to roll back principal %s", principal_id)
            messages.error(
                request,
                _(
                    "Could not provision the mailbox right now. "
                    "Please try again later.",
                ),
            )
            return redirect("users:profile")

        messages.success(request, _("Your dtac.io mailbox is ready."))
        return redirect("users:profile")


mailbox_claim_view = MailboxClaimView.as_view()


class MailboxQrView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        mailbox = request.user.mailboxes.first()
        if mailbox is None:
            raise Http404

        token = signing.dumps({"mb": str(mailbox.pk)}, salt="mailbox-setup")
        setup_url = request.build_absolute_uri(
            reverse("users:mailbox_setup") + f"?token={token}",
        )
        image = qrcode.make(setup_url, image_factory=SvgPathImage)
        buffer = io.BytesIO()
        image.save(buffer)
        return HttpResponse(buffer.getvalue(), content_type="image/svg+xml")


mailbox_qr_view = MailboxQrView.as_view()


class MailboxSetupView(View):
    """Token-protected mail setup page (opened by scanning the QR code)."""

    def get(self, request, *args, **kwargs):
        token = request.GET.get("token", "")
        try:
            data = signing.loads(token, salt="mailbox-setup", max_age=900)
        except signing.BadSignature:
            raise Http404
        mailbox = MemberMailbox.objects.filter(pk=data.get("mb")).first()
        if mailbox is None:
            raise Http404

        context = {
            "address": mailbox.address,
            "password": decrypt_password(mailbox.password_encrypted),
            "imap_host": settings.MAIL_IMAP_HOST,
            "imap_port": settings.MAIL_IMAP_PORT,
            "smtp_host": settings.MAIL_SMTP_HOST,
            "smtp_port": settings.MAIL_SMTP_PORT,
        }

        user_agent = request.META.get("HTTP_USER_AGENT", "")
        if any(name in user_agent for name in ("iPhone", "iPad", "Macintosh")):
            response = HttpResponse(
                render_to_string("users/mailbox_setup.mobileconfig", context),
                content_type="application/x-apple-aspen-config",
            )
        else:
            response = render(request, "users/mailbox_setup.html", context)
        response["Cache-Control"] = "no-store"
        return response


mailbox_setup_view = MailboxSetupView.as_view()


class EmailAddView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        form = AddEmailForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Enter a valid email address."))
            return redirect("users:profile")

        email = form.cleaned_data["email"]
        if email.lower().endswith(f"@{settings.STALWART_DOMAIN}"):
            messages.error(
                request,
                _(
                    "dtac.io addresses are managed as mailboxes. Claim one on this "
                    "page instead of adding it as a login email.",
                ),
            )
            return redirect("users:profile")
        if EmailAddress.objects.filter(email__iexact=email).exists():
            messages.error(request, _("That email address is already in use."))
            return redirect("users:profile")
        if not EmailAddress.objects.can_add_email(request.user):
            messages.error(
                request,
                _("You have reached the maximum number of email addresses."),
            )
            return redirect("users:profile")

        EmailAddress.objects.add_email(request, request.user, email, confirm=True)
        messages.success(request, _("Check your inbox to verify the new address."))
        return redirect("users:profile")


email_add_view = EmailAddView.as_view()


class EmailRemoveView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        email_address = get_object_or_404(EmailAddress, pk=pk, user=request.user)
        if email_address.primary:
            messages.error(request, _("You cannot remove your primary email."))
            return redirect("users:profile")
        email_address.remove()
        messages.success(request, _("Email address removed."))
        return redirect("users:profile")


email_remove_view = EmailRemoveView.as_view()


class EmailPrimaryView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        email_address = get_object_or_404(EmailAddress, pk=pk, user=request.user)
        if not email_address.verified:
            messages.error(request, _("Verify the address before making it primary."))
            return redirect("users:profile")
        email_address.set_as_primary()
        messages.success(request, _("Primary email updated."))
        return redirect("users:profile")


email_primary_view = EmailPrimaryView.as_view()


class EmailResendView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        email_address = get_object_or_404(EmailAddress, pk=pk, user=request.user)
        if email_address.verified:
            messages.info(request, _("That address is already verified."))
            return redirect("users:profile")
        email_address.send_confirmation(request)
        messages.success(request, _("Verification email sent."))
        return redirect("users:profile")


email_resend_view = EmailResendView.as_view()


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
        f"{email}|{message_body}".encode("utf-8"),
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

