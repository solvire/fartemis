import re
import time

from allauth.account.forms import SignupForm
from allauth.socialaccount.forms import SignupForm as SocialSignupForm
from django import forms
from django.contrib.auth import forms as admin_forms
from django.core import signing
from django.forms import EmailField
from django.utils.translation import gettext_lazy as _

from .models import User

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,30}[a-z0-9]$")
RESERVED_USERNAMES = frozenset(
    {
        "admin",
        "administrator",
        "abuse",
        "api",
        "app",
        "billing",
        "contact",
        "dtac",
        "fartemis",
        "ftp",
        "hostmaster",
        "imap",
        "info",
        "mail",
        "mailer-daemon",
        "no-reply",
        "noreply",
        "pop",
        "postmaster",
        "root",
        "sales",
        "security",
        "smtp",
        "support",
        "system",
        "webmaster",
        "www",
    },
)


def validate_username(value):
    """Return an error message for an invalid username, or None if it is fine."""
    value = (value or "").strip().lower()
    if not value:
        return _("Enter a username.")
    if not USERNAME_RE.match(value):
        return _(
            "Use 3 to 32 characters: lowercase letters, digits, dot, dash or "
            "underscore, starting and ending with a letter or digit.",
        )
    if value in RESERVED_USERNAMES:
        return _("That username is reserved.")
    return None


class UserAdminChangeForm(admin_forms.UserChangeForm):
    class Meta(admin_forms.UserChangeForm.Meta):  # type: ignore[name-defined]
        model = User
        field_classes = {"email": EmailField}


class UserAdminCreationForm(admin_forms.UserCreationForm):
    """
    Form for User Creation in the Admin Area.
    To change user signup, see UserSignupForm and UserSocialSignupForm.
    """

    class Meta(admin_forms.UserCreationForm.Meta):  # type: ignore[name-defined]
        model = User
        fields = ("email",)
        field_classes = {"email": EmailField}
        error_messages = {
            "email": {"unique": _("This email has already been taken.")},
        }


class UserSignupForm(SignupForm):
    """
    Form that will be rendered on a user sign up section/screen.
    Collects the member's name in addition to the allauth defaults.
    Check UserSocialSignupForm for accounts created from social.
    """

    first_name = forms.CharField(
        max_length=145,
        label=_("First name"),
        widget=forms.TextInput(attrs={"autocomplete": "given-name"}),
    )
    last_name = forms.CharField(
        max_length=145,
        label=_("Last name"),
        widget=forms.TextInput(attrs={"autocomplete": "family-name"}),
    )

    field_order = ["first_name", "last_name", "email", "password1", "password2"]


class UserSocialSignupForm(SocialSignupForm):
    """
    Renders the form when user has signed up using social accounts.
    Default fields will be added automatically.
    See UserSignupForm otherwise.
    """


class UserProfileForm(forms.ModelForm):
    """
    Editable profile fields for the signed-in member's account page.
    """

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "twitter_handle",
            "linkedin_handle",
            "github_handle",
            "bluesky_handle",
            "substack_url",
        ]

    def clean_username(self):
        value = (self.cleaned_data.get("username") or "").strip().lower()
        if not value:
            return None
        error = validate_username(value)
        if error:
            raise forms.ValidationError(error)
        return value


class AddEmailForm(forms.Form):
    email = forms.EmailField(label=_("Email address"))

# landing page contact form 
PROJECT_TYPE_CHOICES = [
    ('', 'Select project type'), # Placeholder
    ('healthcare', 'Healthcare Data'),
    ('blockchain', 'Blockchain/Crypto'),
    ('fintech', 'Fintech Compliance'),
    ('mobile', 'Mobile Development'),
    ('ai', 'AI/LLM Integration'),
    ('other', 'Other'),
]

class ContactForm(forms.Form):
    first_name = forms.CharField(max_length=100, label='First name',
                                widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'John'}))
    last_name = forms.CharField(max_length=100, label='Last name',
                                widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Doe'}))
    email = forms.EmailField(label='Email',
                            widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'john.doe@example.com'}))
    company = forms.CharField(max_length=100, required=False, label='Company',
                            widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Your company'}))
    project_type = forms.ChoiceField(choices=PROJECT_TYPE_CHOICES, label='Project Type',
                                    widget=forms.Select(attrs={'class': 'form-select'}))
    message = forms.CharField(
        max_length=5000,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'maxlength': '5000',
            'placeholder': 'Tell us about your project and specific needs...',
        }),
        label='Project Details',
    )
    thepot = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'autocomplete': 'off', 'tabindex': '-1'}),
        label="",
    )
    form_started = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'autocomplete': 'off'}),
        label="",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make the empty value for project_type disabled
        self.fields['project_type'].choices[0] = ('', 'Select project type')
        self.fields['project_type'].widget.attrs.update({'onchange': 'this.options[0].disabled = true;'})
        if not self.is_bound:
            self.fields['form_started'].initial = signing.dumps(
                {'purpose': 'contact_form', 'ts': time.time()},
                salt='fartemis.contact.form',
            )

    def _single_line(self, field_name):
        value = self.cleaned_data.get(field_name) or ''
        return ' '.join(value.split())

    def clean_first_name(self):
        return self._single_line('first_name')

    def clean_last_name(self):
        return self._single_line('last_name')

    def clean_company(self):
        return self._single_line('company')

    def clean_message(self):
        message = self.cleaned_data.get('message', '')
        lowered = message.lower()
        links = lowered.count('http://') + lowered.count('https://') + lowered.count('www.')
        if links > 3:
            raise forms.ValidationError('Please limit the number of links in your message.')
        return message

    def clean(self):
        cleaned_data = super().clean()
        token = cleaned_data.get('form_started', '')
        error = 'Please refresh the page and try again.'
        if not token:
            self.add_error(None, error)
            return cleaned_data
        try:
            payload = signing.loads(token, salt='fartemis.contact.form', max_age=7200)
        except signing.BadSignature:
            self.add_error(None, error)
            return cleaned_data
        if not isinstance(payload, dict) or payload.get('purpose') != 'contact_form':
            self.add_error(None, error)
            return cleaned_data
        started = payload.get('ts')
        age = time.time() - started if isinstance(started, (int, float)) else -1
        if age < 2 or age > 7200:
            self.add_error(None, error)
        return cleaned_data
