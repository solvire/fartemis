from django.urls import path

from .views import account_emails_view
from .views import account_mailbox_view
from .views import account_security_view
from .views import article_detail_view
from .views import article_list_view
from .views import contact_submit_view
from .views import contact_view
from .views import email_add_view
from .views import email_primary_view
from .views import email_remove_view
from .views import email_resend_view
from .views import mailbox_claim_view
from .views import mailbox_qr_view
from .views import mailbox_setup_view
from .views import user_detail_view
from .views import user_profile_view
from .views import user_redirect_view
from .views import user_update_view

app_name = "users"
urlpatterns = [
    path("~redirect/", view=user_redirect_view, name="redirect"),
    path("~update/", view=user_update_view, name="update"),
    path("profile/", view=user_profile_view, name="profile"),
    path("account/emails/", view=account_emails_view, name="account_emails"),
    path("account/mailbox/", view=account_mailbox_view, name="account_mailbox"),
    path("account/security/", view=account_security_view, name="account_security"),
    path("mailbox/claim/", view=mailbox_claim_view, name="mailbox_claim"),
    path("mailbox/qr.svg", view=mailbox_qr_view, name="mailbox_qr"),
    path("mailbox/setup/", view=mailbox_setup_view, name="mailbox_setup"),
    path("emails/add/", view=email_add_view, name="email_add"),
    path("emails/<int:pk>/remove/", view=email_remove_view, name="email_remove"),
    path("emails/<int:pk>/primary/", view=email_primary_view, name="email_primary"),
    path("emails/<int:pk>/resend/", view=email_resend_view, name="email_resend"),
    path("<uuid:pk>/", view=user_detail_view, name="detail"),
    path('htmx/contact-submit/', contact_submit_view, name='contact_submit'),
    path('contact/', contact_view, name='contact'),

    path('articles/', article_list_view, name='article_list'),
    path('articles/<slug:slug>/', article_detail_view, name='article_detail'),
]
