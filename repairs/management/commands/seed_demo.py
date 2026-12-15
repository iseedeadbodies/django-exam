from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from repairs.models import Category, Comment, RepairRequest
from repairs.views import MASTERS_GROUP

PASSWORD = 'Remont2026!'

# логин, имя, почта
CLIENTS = [('anna', 'Анна', 'anna@example.com'), ('timur', 'Тимур', 'timur@example.com')]
MASTERS = [('oleg', 'Олег', 'oleg@example.com'), ('dana', 'Дана', 'dana@example.com')]

# клиент, мастер, категория, устройство, неисправность, описание, статус, стоимость, дней назад
REQUESTS = [
    ('anna', 'oleg', 'Ноутбуки', 'Lenovo IdeaPad 3', 'Сильно греется и шумит', 'Через десять минут работы вентилятор шумит на полную.', 'completed', 12000, 60),
    ('anna', 'dana', 'Телефоны', 'iPhone 12', 'Разбит экран', 'Телефон упал, экран в трещинах, сенсор работает.', 'completed', 45000, 45),
    ('anna', 'oleg', 'Ноутбуки', 'HP Pavilion 15', 'Не заряжается', 'Индикатор зарядки не горит, другой блок питания не помог.', 'ready', 18000, 9),
    ('anna', 'dana', 'Бытовая техника', 'Bosch Serie 4', 'Стиральная машина не сливает воду', 'Стирка останавливается, вода остаётся в барабане.', 'in_progress', None, 4),
    ('anna', None, 'Телевизоры', 'Samsung UE43', 'Нет изображения', 'Звук есть, а экран остаётся чёрным.', 'new', None, 1),
    ('anna', None, 'Телефоны', 'Xiaomi Redmi Note 12', 'Быстро садится батарея', 'Полного заряда хватает на три часа.', 'new', None, 0),
    ('timur', 'oleg', 'Ноутбуки', 'ASUS TUF A15', 'Залита клавиатура', 'Пролили чай, часть клавиш не нажимается.', 'completed', 33000, 38),
    ('timur', 'oleg', 'Телевизоры', 'LG 50UP75', 'Не включается', 'После скачка напряжения телевизор не реагирует на пульт.', 'completed', 25000, 30),
    ('timur', 'dana', 'Телефоны', 'Samsung Galaxy S21', 'Не работает микрофон', 'Собеседники меня не слышат, диктофон тоже молчит.', 'completed', 10000, 21),
    ('timur', 'dana', 'Телефоны', 'Google Pixel 6', 'Не работает камера', 'Приложение камеры закрывается сразу после запуска.', 'waiting', 28000, 12),
    ('timur', 'oleg', 'Бытовая техника', 'Philips 3200', 'Кофемашина протекает', 'Вода появляется под корпусом после каждой чашки.', 'cancelled', None, 17),
    ('timur', None, 'Ноутбуки', 'Acer Aspire 5', 'Не загружается Windows', 'При включении появляется синий экран с ошибкой.', 'new', None, 2),
]


class Command(BaseCommand):
    help = 'Заполняет базу демонстрационными данными'

    @transaction.atomic
    def handle(self, *args, **options):
        if RepairRequest.objects.exists() or User.objects.exists():
            self.stdout.write('В базе уже есть данные, ничего не изменено.')
            return

        User.objects.create_superuser('admin', 'admin@example.com', PASSWORD, first_name='Администратор')
        masters_group, _ = Group.objects.get_or_create(name=MASTERS_GROUP)
        users = {}
        for username, name, email in CLIENTS + MASTERS:
            users[username] = User.objects.create_user(username, email, PASSWORD, first_name=name)
        for username, _, _ in MASTERS:
            users[username].groups.add(masters_group)

        for client, master, category, device, title, description, status, cost, days in REQUESTS:
            repair = RepairRequest.objects.create(
                client=users[client],
                master=users.get(master),
                category=Category.objects.get_or_create(name=category)[0],
                device=device, title=title, description=description, status=status, cost=cost,
            )
            # auto_now_add всегда ставит текущую дату, поэтому меняем её через update()
            created = timezone.now() - timedelta(days=days)
            RepairRequest.objects.filter(pk=repair.pk).update(created_at=created)
            if status == 'ready':
                Comment.objects.create(repair_request=repair, author=users[master], text='Заменили разъём питания. Можно забирать.')
                Comment.objects.create(repair_request=repair, author=users[client], text='Спасибо, зайду завтра после обеда.')
            elif status == 'waiting':
                Comment.objects.create(repair_request=repair, author=users[master], text='Заказали модуль камеры, ждём доставку.')

        self.stdout.write(self.style.SUCCESS(f'Готово. Пароль всех аккаунтов: {PASSWORD}'))
