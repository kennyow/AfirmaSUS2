import base64
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from django.contrib.auth.models import AnonymousUser
from django.contrib.staticfiles import finders
from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase, override_settings
from PIL import Image
from core.views.midias import midias


@override_settings(PORTAL_PREVIEW=True)
class SlideCoverTests(SimpleTestCase):
    def setUp(self):
        self.items = json.loads((Path(__file__).resolve().parent.parent / 'slides_apresentacoes.json').read_text(encoding='utf-8'))

    def context(self, items):
        def read(path):
            return items if str(path).endswith('slides_apresentacoes.json') else []
        request = RequestFactory().get('/plataforma/midias/')
        request.user = AnonymousUser()
        with patch('core.views.midias.ler_json', side_effect=read), patch('core.views.midias.album_cards', return_value=[]), patch('core.views.midias.ler_linha_tempo_dinamica', return_value={'events': []}), patch('core.views.midias.render', side_effect=lambda request, name, context: context):
            return midias(request)

    def test_all_five_covers_are_packaged_real_images(self):
        self.assertEqual(len(self.items), 5)
        for item in self.items:
            with self.subTest(title=item['titulo']):
                path = finders.find(item['foto'].removeprefix('/static/'))
                self.assertTrue(path)
                svg = Path(path).read_text(encoding='utf-8')
                image = base64.b64decode(svg.split('base64,')[1].split('"')[0])
                with Image.open(BytesIO(image)) as picture:
                    picture.verify()

    def test_static_covers_render_without_changing_presentation_links(self):
        context = self.context(self.items)
        for original, displayed in zip(self.items, context['apresentacoes']):
            self.assertEqual(displayed['foto_url'], original['foto'])
            self.assertEqual(displayed['link_url'], original.get('link') or original['link_directo'])
        context.update(user=AnonymousUser(), portal_preview=True)
        html = get_template('core/linha_tempo_midias.html').render(context)
        self.assertEqual(html.count('class="slide-thumb-img"'), 5)
        self.assertNotIn('<img src="https://www.canva.com/design/', html)

    def test_missing_cover_never_uses_html_presentation_page_as_image(self):
        context = self.context([{'titulo': 'Sem capa', 'link': 'https://www.canva.com/design/example/view',
                                 'foto': 'https://www.canva.com/design/example/edit'}])
        self.assertEqual(context['apresentacoes'][0]['foto_url'], '')
