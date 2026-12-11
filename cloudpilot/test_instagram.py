import tempfile
from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.template.loader import render_to_string
from cloudpilot.instagram import PublicationForm, catalog


class InstagramTests(TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.settings_override = override_settings(MEDIA_ROOT=self.directory.name)
        self.settings_override.enable()
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(self.settings_override.disable)
        self.member = User.objects.create_user('instagram-editor')
        self.url = reverse('adicionar_instagram')

    def test_url_validation_and_canonicalization(self):
        form = PublicationForm({'url':'https://www.instagram.com/reel/ABC123xyz/?igsh=tracking'})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['url'],'https://www.instagram.com/reel/ABC123xyz/')
        for url in ['https://instagram.com/afirmasusjp/', 'https://instagram.com.evil.test/p/ABC123xyz/', 'https://www.instagram.com/stories/ABC123xyz/', 'http://instagram.com/p/ABC123xyz/', 'https://evil.test/p/ABC123xyz/', 'https://www.instagram.com/p/ABC123xyz/extra/']:
            with self.subTest(url=url):
                self.assertFalse(PublicationForm({'url':url}).is_valid())

    def test_member_can_add_persistent_post_and_duplicate_is_rejected(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url).status_code,200)
        data={'url':'https://www.instagram.com/p/ABC123xyz/?utm_source=test','titulo':'Encontro'}
        self.assertEqual(self.client.post(self.url,data).status_code,302)
        self.assertEqual(catalog()[0]['titulo'],'Encontro')
        self.assertContains(self.client.post(self.url,data),'já está na seção')
        self.assertEqual(len(catalog()),1)

    def test_anonymous_cannot_add_and_csrf_is_required(self):
        data={'url':'https://www.instagram.com/reel/ABC123xyz/'}
        self.assertEqual(self.client.get(self.url).status_code,302)
        self.assertEqual(self.client.post(self.url,data).status_code,302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.member)
        self.assertEqual(csrf.post(self.url,data).status_code,403)
        self.assertEqual(catalog(),[])

    def test_section_hides_editor_for_public_and_escapes_titles(self):
        from django.contrib.auth.models import AnonymousUser
        records=[{'url':'https://www.instagram.com/reel/ABC123xyz/','titulo':'<script>bad</script>','kind':'reel'}]
        public=render_to_string('core/instagram_section.html',{'user':AnonymousUser(),'instagram_publicacoes':records})
        self.assertNotIn('+ Adicionar publicação',public)
        self.assertNotIn('<script>bad</script>',public)
        self.assertIn('Carregar Reel',public)
        self.assertIn('Ver no Instagram',public)
        member=render_to_string('core/instagram_section.html',{'user':self.member,'instagram_publicacoes':records})
        self.assertIn('+ Adicionar publicação',member)

    def test_storage_failure_shows_form_error_without_redirect(self):
        self.client.force_login(self.member)
        with patch('cloudpilot.instagram.default_storage.exists', side_effect=OSError('unavailable')):
            self.assertContains(self.client.post(self.url,{'url':'https://www.instagram.com/p/ABC123xyz/'}),'Não foi possível salvar agora')

