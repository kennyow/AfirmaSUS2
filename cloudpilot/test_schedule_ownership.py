from datetime import time
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from core.models import EscalaTrabalho, Integrante


@override_settings(PORTAL_PREVIEW=True, CALENDARIO_NO_BANCO=True)
class ScheduleOwnershipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('admin', password='test-only')
        cls.alex = User.objects.create_user('alex', password='test-only')
        cls.other = User.objects.create_user('other', password='test-only')
        cls.unlinked = User.objects.create_user('unlinked', password='test-only')
        cls.alex_member = Integrante.objects.create(nome='Alex')
        cls.other_member = Integrante.objects.create(nome='Outra pessoa')

    def setUp(self):
        settings = override_settings(SCHEDULE_USER_LINKS={str(self.alex.pk): self.alex_member.pk, str(self.other.pk): self.other_member.pk})
        settings.enable()
        self.addCleanup(settings.disable)
        self.own = EscalaTrabalho.objects.create(integrante=self.alex_member, dia_semana='Segunda-feira', turno='Manhã', horario_inicio=time(8), horario_fim=time(12))
        self.foreign = EscalaTrabalho.objects.create(integrante=self.other_member, dia_semana='Terça-feira', turno='Tarde', horario_inicio=time(14), horario_fim=time(18))
        self.client.force_login(self.alex)

    def data(self, **overrides):
        return {'dia_semana': 'Quarta-feira', 'turno': 'Tarde', 'horario_inicio': '14:00', 'horario_fim': '18:00', **overrides}

    def test_owner_can_create_edit_and_delete_own_schedules(self):
        edit = reverse('editar_escala', args=[self.own.pk])
        self.assertEqual(self.client.get(edit).status_code, 200)
        self.assertRedirects(self.client.post(edit, self.data()), reverse('pagina_escala'))
        self.own.refresh_from_db()
        self.assertEqual(self.own.dia_semana, 'Quarta-feira')
        self.assertEqual(self.own.integrante_id, self.alex_member.pk)
        self.assertRedirects(self.client.post(reverse('cadastrar_escala'), self.data()), reverse('pagina_escala'))
        self.assertEqual(EscalaTrabalho.objects.filter(integrante=self.alex_member).count(), 2)
        self.assertRedirects(self.client.post(reverse('deletar_escala', args=[self.own.pk])), reverse('pagina_escala'))
        self.assertFalse(EscalaTrabalho.objects.filter(pk=self.own.pk).exists())

    def test_foreign_schedule_cannot_be_opened_edited_deleted_or_moved(self):
        edit = reverse('editar_escala', args=[self.foreign.pk])
        self.assertEqual(self.client.get(edit).status_code, 403)
        self.assertEqual(self.client.post(edit, self.data()).status_code, 403)
        self.assertEqual(self.client.post(reverse('deletar_escala', args=[self.foreign.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('mover_escala', args=[self.foreign.pk]), self.data()).status_code, 403)
        self.foreign.refresh_from_db()
        self.assertEqual(self.foreign.dia_semana, 'Terça-feira')

    def test_forged_member_cannot_create_or_reassign_a_schedule(self):
        for url in (reverse('cadastrar_escala'), reverse('editar_escala', args=[self.own.pk])):
            self.assertEqual(self.client.post(url, self.data(integrante=self.other_member.pk)).status_code, 403)
        self.own.refresh_from_db()
        self.assertEqual(self.own.integrante_id, self.alex_member.pk)
        self.assertEqual(EscalaTrabalho.objects.count(), 2)

    def test_move_changes_day_and_turn_and_reuses_existing_turn_hours(self):
        url = reverse('mover_escala', args=[self.own.pk])
        self.assertEqual(self.client.post(url, {'dia_semana': 'Sexta-feira', 'turno': 'Tarde'}).status_code, 200)
        self.own.refresh_from_db()
        self.assertEqual((self.own.dia_semana, self.own.turno, self.own.horario_inicio, self.own.horario_fim),
                         ('Sexta-feira', 'Tarde', time(14), time(18)))
        self.assertEqual(EscalaTrabalho.objects.count(), 2)

    def test_day_only_move_keeps_custom_hours_and_invalid_targets_do_not_write(self):
        self.own.horario_inicio = time(9)
        self.own.horario_fim = time(11)
        self.own.save()
        url = reverse('mover_escala', args=[self.own.pk])
        self.client.post(url, {'dia_semana': 'Terça-feira', 'turno': 'Manhã'})
        self.own.refresh_from_db()
        self.assertEqual((self.own.horario_inicio, self.own.horario_fim), (time(9), time(11)))
        for data in ({'dia_semana': 'Sábado', 'turno': 'Manhã'}, {'dia_semana': 'Quarta-feira', 'turno': 'inválido'}):
            self.assertEqual(self.client.post(url, data).status_code, 400)
        self.own.refresh_from_db()
        self.assertEqual(self.own.dia_semana, 'Terça-feira')

    def test_admin_can_manage_any_member(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('editar_escala', args=[self.foreign.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('mover_escala', args=[self.foreign.pk]), {'dia_semana': 'Quinta-feira', 'turno': 'Manhã'}).status_code, 200)
        self.assertRedirects(self.client.post(reverse('deletar_escala', args=[self.foreign.pk])), reverse('pagina_escala'))

    def test_public_unlinked_and_csrf_less_requests_are_rejected(self):
        self.client.logout()
        for name in ('editar_escala', 'deletar_escala', 'mover_escala'):
            self.assertEqual(self.client.post(reverse(name, args=[self.own.pk]), self.data()).status_code, 302)
        self.client.force_login(self.unlinked)
        self.assertEqual(self.client.get(reverse('cadastrar_escala')).status_code, 403)
        self.assertEqual(self.client.post(reverse('mover_escala', args=[self.own.pk]), self.data()).status_code, 403)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.alex)
        self.assertEqual(protected.post(reverse('mover_escala', args=[self.own.pk]), self.data()).status_code, 403)
        self.assertEqual(self.client.get(reverse('deletar_escala', args=[self.own.pk])).status_code, 403)

    def test_board_only_exposes_own_controls_and_public_is_read_only(self):
        page = self.client.get(reverse('pagina_escala'))
        self.assertContains(page, f'data-shift-id="{self.own.pk}"')
        self.assertNotContains(page, f'data-shift-id="{self.foreign.pk}"')
        self.assertContains(page, reverse('editar_escala', args=[self.own.pk]))
        self.assertNotContains(page, reverse('editar_escala', args=[self.foreign.pk]))
        self.assertContains(page, '+ Nova Escala')
        self.assertNotContains(page, 'id="open-calendar-note-modal"')
        self.client.logout()
        public = self.client.get(reverse('pagina_escala'))
        self.assertContains(public, self.alex_member.nome)
        self.assertNotContains(public, 'data-shift-id=')
        self.assertNotContains(public, '+ Nova Escala')
