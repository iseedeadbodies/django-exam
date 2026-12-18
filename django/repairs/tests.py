from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from .models import Category, RepairRequest
from .views import MASTERS_GROUP


class RepairTests(TestCase):
    def setUp(self):
        self.anna = User.objects.create_user('anna', password='pass')
        self.timur = User.objects.create_user('timur', password='pass')
        self.oleg = User.objects.create_user('oleg', password='pass')
        self.dana = User.objects.create_user('dana', password='pass')
        group = Group.objects.create(name=MASTERS_GROUP)
        group.user_set.add(self.oleg, self.dana)
        self.phones = Category.objects.create(name='Телефоны')
        self.laptops = Category.objects.create(name='Ноутбуки')
        self.repair = self.make('iPhone 12', 'Разбит экран')

    def make(self, device, title, client=None, category=None, **kwargs):
        return RepairRequest.objects.create(
            client=client or self.anna, category=category or self.phones,
            device=device, title=title, description='Подробное описание', **kwargs,
        )

    def url(self, name, repair=None):
        return reverse(name, args=[(repair or self.repair).pk])

    def form_data(self, **kwargs):
        return {'category': self.phones.pk, 'device': 'Pixel 6', 'title': 'Нет звука',
                'description': 'Динамик молчит совсем', **kwargs}

    def test_guest_is_sent_to_login(self):
        self.assertEqual(self.client.get(reverse('home')).status_code, 200)
        urls = [reverse(n) for n in ('profile', 'statistics', 'request_list', 'request_create')]
        urls += [self.url(n) for n in ('request_detail', 'request_edit', 'request_delete', 'request_manage')]
        for url in urls:
            self.assertRedirects(self.client.get(url), f'{reverse("login")}?next={url}')

    def test_register(self):
        data = {'username': 'newuser', 'first_name': 'Нина', 'email': 'nina@example.com',
                'password1': 'Slozhny-77', 'password2': 'Slozhny-77'}
        self.assertRedirects(self.client.post(reverse('register'), data), reverse('profile'))
        self.assertContains(self.client.get(reverse('profile')), 'nina@example.com')
        self.client.logout()
        response = self.client.post(reverse('register'), {**data, 'username': 'other'})
        self.assertContains(response, 'уже зарегистрирован')

    def test_client_creates_edits_and_deletes_request(self):
        self.client.force_login(self.anna)
        # Подмена клиента через POST не работает
        self.client.post(reverse('request_create'), self.form_data(client=self.timur.pk))
        repair = RepairRequest.objects.get(device='Pixel 6')
        self.assertEqual(repair.client, self.anna)
        self.client.post(self.url('request_edit', repair), self.form_data(title='Хрипит звук'))
        repair.refresh_from_db()
        self.assertEqual(repair.title, 'Хрипит звук')
        self.client.post(self.url('request_delete', repair))
        self.assertFalse(RepairRequest.objects.filter(pk=repair.pk).exists())

    def test_form_rules(self):
        self.client.force_login(self.anna)
        response = self.client.post(reverse('request_create'), self.form_data(device='IPHONE 12'))
        self.assertContains(response, 'уже есть незакрытая заявка')
        response = self.client.post(reverse('request_create'), self.form_data(description='Сломан'))
        self.assertContains(response, 'минимум 10 символов')
        self.assertEqual(RepairRequest.objects.count(), 1)

    def test_request_text_validation(self):
        self.client.force_login(self.anna)
        for field, value, error in [
            ('device', '123', 'Укажите марку и модель'),
            ('title', '12345', 'Назовите неисправность словами'),
            ('title', 'ой', 'Назовите неисправность словами'),
            ('description', '1234567890', 'Опишите неисправность словами'),
            ('description', 'а' * 2001, 'максимум 2000 символов'),
        ]:
            with self.subTest(field=field, value=value[:15]):
                response = self.client.post(reverse('request_create'), self.form_data(**{field: value}))
                self.assertContains(response, error)
        # Лишние пробелы не помогают обойти проверку на повтор
        response = self.client.post(reverse('request_create'), self.form_data(device='iPhone   12'))
        self.assertContains(response, 'уже есть незакрытая заявка')
        self.assertEqual(RepairRequest.objects.count(), 1)

    def test_register_validation(self):
        data = {'username': 'newuser', 'first_name': 'Анна-Мария', 'email': 'New@Example.com',
                'password1': 'Slozhny-77', 'password2': 'Slozhny-77'}
        for field, value, error in [
            ('username', 'ab', 'минимум 3 символа'),
            ('username', 'ANNA', 'уже существует'),
            ('first_name', '12', 'минимум 2 буквы'),
            ('first_name', 'Анна1', 'только буквы'),
            ('email', 'не почта', 'адрес электронной почты'),
            ('password2', 'Drugoy-77', 'не совпадают'),
        ]:
            with self.subTest(field=field, value=value):
                response = self.client.post(reverse('register'), {**data, field: value})
                self.assertContains(response, error)
        self.assertRedirects(self.client.post(reverse('register'), data), reverse('profile'))
        self.assertEqual(User.objects.get(username='newuser').email, 'new@example.com')

    def test_cost_limit(self):
        RepairRequest.objects.update(status='in_progress', master=self.oleg)
        self.client.force_login(self.oleg)
        response = self.client.post(self.url('request_manage'), {'status': 'ready', 'cost': '10000001'})
        self.assertContains(response, 'Слишком большая стоимость')

    def test_other_client_has_no_access(self):
        self.client.force_login(self.timur)
        for name in ('request_detail', 'request_edit', 'request_delete'):
            self.assertEqual(self.client.get(self.url(name)).status_code, 404)
        self.assertEqual(self.client.post(self.url('request_delete')).status_code, 404)
        self.assertEqual(self.client.post(self.url('comment_create'), {'text': 'привет'}).status_code, 404)
        self.assertEqual(self.client.post(self.url('request_accept')).status_code, 403)
        self.assertNotContains(self.client.get(reverse('request_list')), 'iPhone 12')

    def test_master_workflow(self):
        self.client.force_login(self.oleg)
        updated_at = self.repair.updated_at
        self.client.post(self.url('request_accept'))
        self.repair.refresh_from_db()
        self.assertGreater(self.repair.updated_at, updated_at)
        self.assertEqual((self.repair.master, self.repair.status), (self.oleg, 'in_progress'))

        manage = self.url('request_manage')
        self.assertContains(self.client.post(manage, {'status': 'ready', 'cost': ''}), 'Укажите стоимость')
        self.assertContains(self.client.post(manage, {'status': 'ready', 'cost': '-5'}), 'больше нуля')
        self.assertEqual(self.client.post(manage, {'status': 'new'}).status_code, 200)
        self.assertRedirects(self.client.post(manage, {'status': 'completed', 'cost': '5000'}), self.url('request_detail'))
        # Закрытую заявку менять нельзя
        self.assertEqual(self.client.get(manage).status_code, 403)

    def test_second_master_cannot_take_or_manage(self):
        self.client.force_login(self.oleg)
        self.client.post(self.url('request_accept'))
        self.client.force_login(self.dana)
        self.client.post(self.url('request_accept'))
        self.repair.refresh_from_db()
        self.assertEqual(self.repair.master, self.oleg)
        self.assertEqual(self.client.get(self.url('request_manage')).status_code, 403)

    def test_client_cannot_edit_accepted_request(self):
        RepairRequest.objects.update(status='in_progress', master=self.oleg)
        self.client.force_login(self.anna)
        self.assertEqual(self.client.get(self.url('request_edit')).status_code, 404)
        self.assertEqual(self.client.post(self.url('request_delete')).status_code, 404)

    def test_search_filter_and_sort(self):
        self.make('HP 15', 'Разбит экран', category=self.laptops, cost=100)
        self.make('Pixel 6', 'Нет звука', cost=300)
        self.client.force_login(self.anna)

        def devices(**params):
            page = self.client.get(reverse('request_list'), params).context['page']
            return [repair.device for repair in page]

        self.assertEqual(devices(q='ЭКРАН', category=self.laptops.pk), ['HP 15'])
        self.assertEqual(devices(sort='expensive'), ['Pixel 6', 'HP 15', 'iPhone 12'])
        self.assertEqual(devices(sort='cheap'), ['HP 15', 'Pixel 6', 'iPhone 12'])
        # Неверные параметры не ломают страницу
        self.assertEqual(len(devices(sort='x', category='abc', status='y', page='z')), 3)
        response = self.client.get(reverse('request_list'), {'q': 'холодильник'})
        self.assertContains(response, 'ничего не найдено')

    def test_statistics(self):
        self.make('A', 'a', status='completed', cost=1000, master=self.oleg)
        self.make('B', 'b', status='completed', cost=3000, master=self.oleg, client=self.timur)
        self.make('C', 'c', status='ready', cost=9000, master=self.oleg)
        self.client.force_login(self.oleg)
        context = self.client.get(reverse('statistics')).context
        self.assertEqual(context['totals'], {
            'count': 2, 'total': 4000, 'average': 2000, 'minimum': 1000, 'maximum': 3000,
        })
        master = context['masters'].get()
        self.assertEqual((master.count, master.completed, master.total), (3, 2, 4000))
        self.client.force_login(self.anna)
        context = self.client.get(reverse('statistics')).context
        self.assertEqual(context['totals']['total'], 1000)
        self.assertIsNone(context['masters'])

    def test_repair_progress(self):
        self.client.force_login(self.anna)
        for status, done in [('new', 1), ('in_progress', 2), ('waiting', 2), ('ready', 3), ('completed', 4)]:
            with self.subTest(status=status):
                RepairRequest.objects.update(status=status)
                self.assertContains(self.client.get(self.url('request_detail')), '<li class="done">', count=done)
        RepairRequest.objects.update(status='cancelled')
        self.assertNotContains(self.client.get(self.url('request_detail')), 'class="track"')

    def test_admin_pages(self):
        self.client.force_login(User.objects.create_superuser('admin', password='pass'))
        for model in ('category', 'repairrequest', 'comment'):
            self.assertEqual(self.client.get(reverse(f'admin:repairs_{model}_changelist'), {'q': 'a'}).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:repairs_repairrequest_change', args=[self.repair.pk])).status_code, 200)
