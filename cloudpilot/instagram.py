"""Curated public Instagram permalinks, persisted independently in R2."""
import json
import logging
import re
from urllib.parse import urlsplit

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

PREFIX = 'instagram-publicacoes'


class PublicationForm(forms.Form):
    url = forms.URLField(label='Link da publicação ou Reel', max_length=500,
        widget=forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://www.instagram.com/reel/…/'}))
    titulo = forms.CharField(label='Título (opcional)', max_length=120, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}))

    def clean_url(self):
        parsed = urlsplit(self.cleaned_data['url'])
        match = re.fullmatch(r'/(p|reel)/([A-Za-z0-9_-]{5,80})/?', parsed.path)
        if (parsed.scheme != 'https' or parsed.netloc.lower() not in {'instagram.com', 'www.instagram.com'} or not match):
            raise forms.ValidationError('Informe o link HTTPS de uma publicação (/p/) ou Reel (/reel/) do Instagram. Links de perfil e Stories não são aceitos.')
        self.shortcode = match[2]
        self.kind = match[1]
        return f'https://www.instagram.com/{self.kind}/{self.shortcode}/'


def catalog():
    try:
        filenames = default_storage.listdir(PREFIX)[1]
    except FileNotFoundError:
        return []
    records = []
    for name in filenames:
        if not re.fullmatch(r'[A-Za-z0-9_-]{5,80}\.json', name):
            continue
        try:
            with default_storage.open(f'{PREFIX}/{name}', 'rb') as source:
                item = json.load(source)
            form = PublicationForm(item)
            if form.is_valid():
                records.append({**item, **form.cleaned_data, 'kind': form.kind})
        except (ValueError, OSError):
            logging.getLogger(__name__).warning('Registro inválido no catálogo de Instagram.')
    return sorted(records, key=lambda item: item.get('created_at', ''), reverse=True)


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def add_publication(request):
    form = PublicationForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        key = f'{PREFIX}/{form.shortcode}.json'
        try:
            if default_storage.exists(key):
                form.add_error('url', 'Esta publicação já está na seção do Instagram.')
            else:
                item = {**form.cleaned_data, 'created_at': timezone.now().isoformat()}
                default_storage.save(key, ContentFile(json.dumps(item, ensure_ascii=False).encode('utf-8')))
                messages.success(request, 'Publicação adicionada ao Instagram da apresentação.')
                return redirect('/#afirmasus-instagram')
        except Exception:
            logging.getLogger(__name__).exception('Falha ao cadastrar publicação do Instagram.')
            form.add_error(None, 'Não foi possível salvar agora. Tente novamente.')
    return render(request, 'core/instagram_form.html', {'form': form})

