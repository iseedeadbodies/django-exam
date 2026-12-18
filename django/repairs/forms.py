from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Category, Comment, RepairRequest

MAX_COST = 10_000_000


def clean_text(value, min_length, message):
    """Убирает лишние пробелы, проверяет длину и наличие хотя бы одной буквы."""
    value = ' '.join(value.split())
    if len(value) < min_length or not any(char.isalpha() for char in value):
        raise forms.ValidationError(message)
    return value


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(label='Имя', max_length=150)
    email = forms.EmailField(label='Электронная почта')

    class Meta:
        model = User
        fields = ['username', 'first_name', 'email']

    def clean_username(self):
        # Django проверяет, что логин не занят; если занят, вернётся None
        username = super().clean_username()
        if username and len(username) < 3:
            raise forms.ValidationError('Логин слишком короткий: минимум 3 символа.')
        return username

    def clean_first_name(self):
        name = clean_text(self.cleaned_data['first_name'], 2, 'Введите имя: минимум 2 буквы.')
        if not all(char.isalpha() or char in " -'’" for char in name):
            raise forms.ValidationError('Имя может содержать только буквы, пробел, дефис и апостроф.')
        return name

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Пользователь с такой почтой уже зарегистрирован.')
        return email


class RepairRequestForm(forms.ModelForm):
    """Форма клиента. Клиент записан в instance.client ещё до проверки."""

    class Meta:
        model = RepairRequest
        fields = ['category', 'device', 'title', 'description']
        widgets = {
            'device': forms.TextInput(attrs={'placeholder': 'Например, Lenovo IdeaPad 3'}),
            'title': forms.TextInput(attrs={'placeholder': 'Например, не включается'}),
            'description': forms.Textarea(attrs={
                'rows': 5, 'maxlength': 2000,
                'placeholder': 'Когда появилась неисправность и что ей предшествовало',
            }),
        }

    def clean_title(self):
        return clean_text(
            self.cleaned_data['title'], 5, 'Назовите неисправность словами: минимум 5 символов.',
        )

    def clean_description(self):
        description = self.cleaned_data['description']
        if len(description) < 10:
            raise forms.ValidationError('Опишите неисправность подробнее: минимум 10 символов.')
        if len(description) > 2000:
            raise forms.ValidationError('Описание слишком длинное: максимум 2000 символов.')
        if not any(char.isalpha() for char in description):
            raise forms.ValidationError('Опишите неисправность словами.')
        return description

    def clean_device(self):
        """Правило: на одно устройство - только одна незакрытая заявка."""
        device = clean_text(self.cleaned_data['device'], 2, 'Укажите марку и модель устройства.')
        duplicates = (
            RepairRequest.objects
            .filter(client=self.instance.client, device__iexact=device)
            .exclude(status__in=RepairRequest.CLOSED_STATUSES)
            .exclude(pk=self.instance.pk)
        )
        if duplicates.exists():
            raise forms.ValidationError('У вас уже есть незакрытая заявка на это устройство.')
        return device


class ManageRequestForm(forms.ModelForm):
    """Форма мастера: статус и стоимость."""

    class Meta:
        model = RepairRequest
        fields = ['status', 'cost']
        widgets = {'cost': forms.NumberInput(attrs={'min': '0.01', 'max': MAX_COST, 'step': '0.01'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Принятую заявку нельзя снова сделать новой
        self.fields['status'].choices = [
            choice for choice in RepairRequest.Status.choices
            if choice[0] != RepairRequest.Status.NEW
        ]

    def clean_cost(self):
        cost = self.cleaned_data['cost']
        if cost is not None and cost <= 0:
            raise forms.ValidationError('Стоимость должна быть больше нуля.')
        if cost is not None and cost > MAX_COST:
            raise forms.ValidationError('Слишком большая стоимость: максимум 10 000 000 ₸.')
        return cost

    def clean(self):
        cleaned_data = super().clean()
        needs_cost = [RepairRequest.Status.READY, RepairRequest.Status.COMPLETED]
        if (
            cleaned_data.get('status') in needs_cost
            and cleaned_data.get('cost') is None
            and 'cost' not in self.errors
        ):
            self.add_error('cost', 'Укажите стоимость, прежде чем выдавать технику.')
        return cleaned_data


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ['text']
        widgets = {'text': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Напишите сообщение'})}


class RequestFilterForm(forms.Form):
    """Поиск, фильтры и сортировка списка. Данные приходят через GET."""

    SORT_CHOICES = [
        ('new', 'Сначала новые'),
        ('old', 'Сначала старые'),
        ('expensive', 'Сначала дорогие'),
        ('cheap', 'Сначала дешёвые'),
    ]

    q = forms.CharField(
        label='Поиск', required=False,
        widget=forms.TextInput(attrs={'type': 'search', 'placeholder': 'Устройство или неисправность'}),
    )
    status = forms.ChoiceField(
        label='Статус', required=False,
        choices=[('', 'Все статусы')] + RepairRequest.Status.choices,
    )
    category = forms.ModelChoiceField(
        label='Вид техники', required=False,
        queryset=Category.objects.all(), empty_label='Вся техника',
    )
    sort = forms.ChoiceField(label='Сортировка', required=False, choices=SORT_CHOICES)
