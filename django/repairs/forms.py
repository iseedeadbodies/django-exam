from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Category, Comment, RepairRequest


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(label='Имя', max_length=150)
    email = forms.EmailField(label='Электронная почта')

    class Meta:
        model = User
        fields = ['username', 'first_name', 'email']

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Пользователь с такой почтой уже зарегистрирован.')
        return email


class RepairRequestForm(forms.ModelForm):
    """Форма клиента. Клиент записан в instance.client ещё до проверки."""

    class Meta:
        model = RepairRequest
        fields = ['category', 'device', 'title', 'description']
        widgets = {'description': forms.Textarea(attrs={'rows': 5})}

    def clean_description(self):
        description = self.cleaned_data['description']
        if len(description) < 10:
            raise forms.ValidationError('Опишите неисправность подробнее: минимум 10 символов.')
        return description

    def clean_device(self):
        """Правило: на одно устройство - только одна незакрытая заявка."""
        device = self.cleaned_data['device']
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
        widgets = {'text': forms.Textarea(attrs={'rows': 3})}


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
