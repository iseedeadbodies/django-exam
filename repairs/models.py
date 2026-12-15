from django.conf import settings
from django.db import models
from django.urls import reverse


class Category(models.Model):
    """Вид техники: ноутбуки, телефоны и так далее."""

    name = models.CharField('название', max_length=100, unique=True)

    class Meta:
        verbose_name = 'категория'
        verbose_name_plural = 'категории'
        ordering = ['name']

    def __str__(self):
        return self.name


class RepairRequest(models.Model):
    """Заявка клиента на ремонт."""

    class Status(models.TextChoices):
        NEW = 'new', 'Новая'
        IN_PROGRESS = 'in_progress', 'В работе'
        WAITING = 'waiting', 'Ждёт запчасти'
        READY = 'ready', 'Готова к выдаче'
        COMPLETED = 'completed', 'Выдана'
        CANCELLED = 'cancelled', 'Отменена'

    # Заявки с этими статусами уже закрыты, менять их нельзя
    CLOSED_STATUSES = [Status.COMPLETED, Status.CANCELLED]

    # CASCADE: при удалении клиента удаляются и его заявки
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='repair_requests',
        verbose_name='клиент',
    )
    # SET_NULL: при удалении мастера заявка остаётся, но без мастера
    master = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='assigned_requests',
        verbose_name='мастер',
        null=True,
        blank=True,
    )
    # PROTECT: нельзя удалить категорию, пока в ней есть заявки
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='repair_requests',
        verbose_name='вид техники',
    )
    device = models.CharField('устройство', max_length=150, help_text='Марка и модель')
    title = models.CharField('неисправность', max_length=150, help_text='Коротко, одной фразой')
    description = models.TextField('описание')
    status = models.CharField(
        'статус', max_length=20, choices=Status.choices, default=Status.NEW
    )
    cost = models.DecimalField(
        'стоимость, ₸', max_digits=10, decimal_places=2, null=True, blank=True
    )
    created_at = models.DateTimeField('создана', auto_now_add=True)
    updated_at = models.DateTimeField('изменена', auto_now=True)

    class Meta:
        verbose_name = 'заявка'
        verbose_name_plural = 'заявки'
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cost__isnull=True) | models.Q(cost__gt=0),
                name='cost_is_positive',
                violation_error_message='Стоимость должна быть больше нуля.',
            ),
        ]

    def __str__(self):
        return f'№{self.pk} {self.device}: {self.title}'

    def get_absolute_url(self):
        return reverse('request_detail', args=[self.pk])

    @property
    def is_closed(self):
        return self.status in self.CLOSED_STATUSES


class Comment(models.Model):
    """Сообщение клиента или мастера в заявке."""

    repair_request = models.ForeignKey(
        RepairRequest,
        on_delete=models.CASCADE,
        related_name='comments',
        verbose_name='заявка',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='comments',
        verbose_name='автор',
    )
    text = models.TextField('сообщение', max_length=1000)
    created_at = models.DateTimeField('создано', auto_now_add=True)

    class Meta:
        verbose_name = 'комментарий'
        verbose_name_plural = 'комментарии'
        ordering = ['created_at']

    def __str__(self):
        return f'{self.author}: {self.text[:40]}'
