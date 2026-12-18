from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, F, Max, Min, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import DeleteView, DetailView, UpdateView

from .forms import (
    CommentForm, ManageRequestForm, RegisterForm, RepairRequestForm, RequestFilterForm,
)
from .models import Category, RepairRequest

Status = RepairRequest.Status

MASTERS_GROUP = 'Мастера'


# --- Права доступа ---

def is_master(user):
    """Мастер - это пользователь из группы «Мастера» или администратор."""
    return user.is_superuser or user.groups.filter(name=MASTERS_GROUP).exists()


def get_visible_requests(user):
    """Мастер видит все заявки, клиент - только свои."""
    requests = RepairRequest.objects.select_related('client', 'master', 'category')
    if is_master(user):
        return requests
    return requests.filter(client=user)


# --- Общие страницы ---

def home(request):
    return render(request, 'repairs/home.html', {
        'categories': Category.objects.all(),
        'completed_count': RepairRequest.objects.filter(status=Status.COMPLETED).count(),
    })


def register(request):
    if request.user.is_authenticated:
        return redirect('profile')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Вы зарегистрированы. Теперь можно создать заявку.')
            return redirect('profile')
    else:
        form = RegisterForm()
    return render(request, 'registration/register.html', {'form': form})


@login_required
def profile(request):
    master = is_master(request.user)
    if master:
        requests = request.user.assigned_requests.all()
    else:
        requests = request.user.repair_requests.all()
    active = requests.exclude(status__in=RepairRequest.CLOSED_STATUSES)
    return render(request, 'repairs/profile.html', {
        'is_master': master,
        'total': requests.count(),
        'active_requests': active.select_related('category'),
        'ready_count': requests.filter(status=Status.READY).count(),
    })


# --- Заявки ---

@login_required
def request_list(request):
    requests = get_visible_requests(request.user)
    form = RequestFilterForm(request.GET)
    form.is_valid()  # заполняет cleaned_data; неверные параметры туда не попадают
    filters = form.cleaned_data

    # Каждый filter() сужает предыдущий результат, поэтому условия работают вместе
    if filters.get('q'):
        requests = requests.filter(
            Q(device__icontains=filters['q']) | Q(title__icontains=filters['q'])
        )
    if filters.get('status'):
        requests = requests.filter(status=filters['status'])
    if filters.get('category'):
        requests = requests.filter(category=filters['category'])

    # nulls_last: заявки без стоимости всегда в конце
    sort_options = {
        'new': '-created_at',
        'old': 'created_at',
        'expensive': F('cost').desc(nulls_last=True),
        'cheap': F('cost').asc(nulls_last=True),
    }
    requests = requests.order_by(sort_options[filters.get('sort') or 'new'], '-pk')

    page = Paginator(requests, 10).get_page(request.GET.get('page'))
    return render(request, 'repairs/request_list.html', {
        'form': form,
        'page': page,
        'is_master': is_master(request.user),
    })


class RequestDetailView(LoginRequiredMixin, DetailView):
    template_name = 'repairs/request_detail.html'
    context_object_name = 'repair'

    def get_queryset(self):
        # Чужой заявки здесь нет, поэтому клиент получит ошибку 404
        return get_visible_requests(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        repair = self.object
        is_new = repair.status == Status.NEW
        context['comments'] = repair.comments.select_related('author')
        context['comment_form'] = CommentForm()
        context['can_edit'] = is_new and repair.client == user
        context['can_accept'] = is_new and is_master(user) and repair.client != user
        context['can_manage'] = repair.master == user and not repair.is_closed
        return context


@login_required
def request_create(request):
    if request.method == 'POST':
        # Клиента берём из сессии, а не из формы, чтобы его нельзя было подменить
        form = RepairRequestForm(request.POST, instance=RepairRequest(client=request.user))
        if form.is_valid():
            repair = form.save()
            messages.success(request, f'Заявка №{repair.pk} создана.')
            return redirect(repair)
    else:
        form = RepairRequestForm()
    return render(request, 'repairs/request_form.html', {'form': form})


class OwnNewRequestMixin(LoginRequiredMixin):
    """Менять и удалять можно только свою заявку и только пока она новая."""

    context_object_name = 'repair'

    def get_queryset(self):
        return RepairRequest.objects.filter(client=self.request.user, status=Status.NEW)


class RequestUpdateView(OwnNewRequestMixin, UpdateView):
    form_class = RepairRequestForm
    template_name = 'repairs/request_form.html'

    def form_valid(self, form):
        messages.success(self.request, 'Изменения сохранены.')
        return super().form_valid(form)


class RequestDeleteView(OwnNewRequestMixin, DeleteView):
    template_name = 'repairs/request_confirm_delete.html'
    success_url = reverse_lazy('request_list')

    def form_valid(self, form):
        messages.success(self.request, 'Заявка удалена.')
        return super().form_valid(form)


@login_required
@require_POST
def request_accept(request, pk):
    """Мастер берёт новую заявку себе."""
    if not is_master(request.user):
        raise PermissionDenied
    repair = get_object_or_404(RepairRequest, pk=pk)
    if repair.client == request.user:
        raise PermissionDenied
    # Статус проверяется в том же запросе UPDATE: если два мастера нажмут
    # кнопку одновременно, заявку получит только один
    accepted = RepairRequest.objects.filter(pk=pk, status=Status.NEW).update(
        master=request.user, status=Status.IN_PROGRESS,
        updated_at=timezone.now(),  # update() не обновляет поля auto_now сам
    )
    if accepted:
        messages.success(request, 'Вы приняли заявку в работу.')
    else:
        messages.error(request, 'Эту заявку уже принял другой мастер.')
    return redirect(repair)


@login_required
def request_manage(request, pk):
    """Мастер меняет статус и стоимость своей заявки."""
    repair = get_object_or_404(RepairRequest, pk=pk)
    if repair.master != request.user or repair.is_closed:
        raise PermissionDenied
    if request.method == 'POST':
        form = ManageRequestForm(request.POST, instance=repair)
        if form.is_valid():
            form.save()
            messages.success(request, 'Заявка обновлена.')
            return redirect(repair)
    else:
        form = ManageRequestForm(instance=repair)
    return render(request, 'repairs/request_manage.html', {'form': form, 'repair': repair})


@login_required
@require_POST
def comment_create(request, pk):
    repair = get_object_or_404(get_visible_requests(request.user), pk=pk)
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.repair_request = repair
        comment.author = request.user
        comment.save()
    else:
        messages.error(request, 'Сообщение не отправлено: ' + ' '.join(form.errors['text']))
    return redirect(repair)


# --- Статистика ---

@login_required
def statistics(request):
    """Мастер видит статистику всего сервиса, клиент - только своих заявок."""
    requests = get_visible_requests(request.user)

    # aggregate() возвращает один словарь с итогами по всем записям.
    # Деньги считаем только по выданным заявкам: там стоимость окончательная.
    totals = requests.filter(status=Status.COMPLETED).aggregate(
        count=Count('id'),
        total=Sum('cost'),
        average=Avg('cost'),
        minimum=Min('cost'),
        maximum=Max('cost'),
    )

    # values() + annotate() - отдельный результат для каждой группы.
    # order_by() без параметров убирает сортировку модели, иначе она испортит группы.
    by_status = dict(
        requests.order_by().values('status').annotate(count=Count('id'))
        .values_list('status', 'count')
    )
    status_rows = [(label, by_status.get(value, 0)) for value, label in Status.choices]

    completed = Q(status=Status.COMPLETED)
    by_category = (
        requests.order_by().values('category__name')
        .annotate(
            count=Count('id'),
            completed=Count('id', filter=completed),
            total=Sum('cost', filter=completed),
            average=Avg('cost', filter=completed),
        )
        .order_by('-count', 'category__name')
    )

    masters = None
    if is_master(request.user):
        done = Q(assigned_requests__status=Status.COMPLETED)
        masters = (
            User.objects.filter(assigned_requests__isnull=False)
            .annotate(
                count=Count('assigned_requests'),
                completed=Count('assigned_requests', filter=done),
                total=Sum('assigned_requests__cost', filter=done),
            )
            .order_by('-completed', 'username')
        )

    return render(request, 'repairs/statistics.html', {
        'all_count': requests.count(),
        'totals': totals,
        'status_rows': status_rows,
        'by_category': by_category,
        'masters': masters,
    })
