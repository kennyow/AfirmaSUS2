import json
import logging
import os
import tempfile
import uuid
from datetime import date, time
from pathlib import Path

from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.http import HttpResponseForbidden, JsonResponse
from cloudpilot.schedule_access import owner_id, can_manage
from ..models import Local, Atividade, EscalaTrabalho, NotaCalendario
from ..forms import LocalForm, AtividadeForm, EscalaForm

logger = logging.getLogger(__name__)
CALENDARIO_NOTAS_PATH = settings.DATA_DIR / 'calendario_notas.json'


def _carregar_notas_calendario():
    if getattr(settings, 'CALENDARIO_NO_BANCO', False):
        return list(NotaCalendario.objects.order_by('pk').values_list('dados', flat=True))
    try:
        with CALENDARIO_NOTAS_PATH.open(encoding='utf-8') as arquivo:
            notas = json.load(arquivo)
    except FileNotFoundError:
        return []

    if not isinstance(notas, list) or not all(isinstance(nota, dict) for nota in notas):
        raise ValueError("O arquivo de notas deve conter uma lista de objetos JSON.")
    for nota in notas:
        if not all(isinstance(nota.get(campo), str) and nota[campo] for campo in ('id', 'title', 'start')):
            raise ValueError("Cada nota deve conter id, título e data válidos.")
        date.fromisoformat(nota['start'])
    return notas


def _salvar_notas_calendario(notas):
    CALENDARIO_NOTAS_PATH.parent.mkdir(parents=True, exist_ok=True)
    caminho_temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-8',
            dir=CALENDARIO_NOTAS_PATH.parent,
            delete=False,
        ) as arquivo:
            caminho_temporario = Path(arquivo.name)
            json.dump(notas, arquivo, ensure_ascii=False, indent=2)
            arquivo.write('\n')
        os.replace(caminho_temporario, CALENDARIO_NOTAS_PATH)
    finally:
        if caminho_temporario and caminho_temporario.exists():
            caminho_temporario.unlink()

@login_required
def cadastrar_local(request):
    if request.method == 'POST':
        form = LocalForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Novo local cadastrado com sucesso no mapa!")
            return redirect('pagina_mapa')
    else:
        form = LocalForm()

    return render(request, 'core/form_local.html', {'form': form})

@login_required
def cadastrar_atividade(request):
    if request.method == 'POST':
        form = AtividadeForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, "Atividade cadastrada com sucesso!")
            return redirect('pagina_escala')
    else:
        form = AtividadeForm()

    return render(request, 'core/form_atividade.html', {'form': form})

@login_required
def deletar_local(request, local_id):
    local = get_object_or_404(Local, pk=local_id)
    local.delete()
    messages.warning(request, "Local removido com sucesso do mapa.")
    return redirect('pagina_mapa')

CALENDAR_NOTE_CATEGORIES = {
    'Reunião': ('#9B1C84', '#FFFFFF'),
    'Eventos': ('#F7881A', '#212529'),
    'Outras Atividades': ('#F93260', '#000000'),
}


def pagina_escala(request):
    escalas = EscalaTrabalho.objects.select_related('integrante', 'local').all()
    dias = ['Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira', 'Sexta-feira']
    turnos_por_dia = {dia: {'Manhã': [], 'Tarde': []} for dia in dias}
    for escala in escalas.filter(dia_semana__in=dias):
        escala.pode_editar = can_manage(request.user, escala)
        turnos_por_dia[escala.dia_semana].setdefault(escala.turno, []).append(escala)

    calendario_eventos = []
    calendario_erro = None
    try:
        for evento in _carregar_notas_calendario():
            evento_formatado = evento.copy()
            evento_formatado.setdefault('backgroundColor', '#381246')
            evento_formatado['extendedProps'] = {
                'description': evento.get('description', ''),
                'isNote': True,
            }
            if evento_formatado.get('end') == evento_formatado.get('start'):
                evento_formatado.pop('end')
            calendario_eventos.append(evento_formatado)
    except (OSError, json.JSONDecodeError, ValueError):
        logger.exception("Não foi possível carregar o calendário de atividades em %s.", CALENDARIO_NOTAS_PATH)
        calendario_erro = "Não foi possível carregar o calendário. Verifique o arquivo calendario_notas.json."

    context = {
        'turnos_por_dia': turnos_por_dia,
        'calendario_eventos': calendario_eventos,
        'calendario_erro': calendario_erro,
        'categorias_notas': CALENDAR_NOTE_CATEGORIES,
        'pode_criar_escala': request.user.is_authenticated and (request.user.is_superuser or owner_id(request.user) is not None),
    }
    return render(request, 'core/escala.html', context)

@login_required
def cadastrar_escala(request, escala_id=None):
    escala = get_object_or_404(EscalaTrabalho, pk=escala_id) if escala_id is not None else None
    integrante_id = owner_id(request.user)
    if not request.user.is_superuser:
        if integrante_id is None or (escala is not None and not can_manage(request.user, escala)):
            return HttpResponseForbidden('Você pode alterar apenas os seus horários. Solicite ao administrador o vínculo da sua conta, se necessário.')
        if request.method == 'POST' and request.POST.get('integrante') not in (None, '', str(integrante_id)):
            return HttpResponseForbidden('Você pode cadastrar ou editar apenas os seus horários.')
    if request.method == 'POST':
        form = EscalaForm(request.POST, instance=escala)
        if not request.user.is_superuser:
            form.fields['integrante'].queryset = form.fields['integrante'].queryset.filter(pk=integrante_id)
            form.fields['integrante'].disabled = True
            form.initial['integrante'] = integrante_id
        if form.is_valid():
            if escala is not None and not request.user.is_superuser:
                if not EscalaTrabalho.objects.filter(pk=escala.pk, integrante_id=integrante_id).update(**form.cleaned_data):
                    return HttpResponseForbidden('Este horário não pertence mais à sua conta. Atualize a página.')
            else:
                form.save()
            messages.success(request, "Escala salva com sucesso!")
            return redirect('pagina_escala')
    else:
        form = EscalaForm(instance=escala)
        if not request.user.is_superuser:
            form.fields['integrante'].queryset = form.fields['integrante'].queryset.filter(pk=integrante_id)
            form.fields['integrante'].disabled = True
            form.initial['integrante'] = integrante_id

    return render(request, 'core/form_escala.html', {'form': form, 'editando': escala is not None})


@login_required
@require_POST
def deletar_escala(request, escala_id):
    escala = get_object_or_404(EscalaTrabalho, pk=escala_id)
    if not can_manage(request.user, escala):
        return HttpResponseForbidden('Você pode excluir apenas os seus horários.')
    queryset = EscalaTrabalho.objects.filter(pk=escala.pk)
    if not request.user.is_superuser:
        queryset = queryset.filter(integrante_id=owner_id(request.user))
    queryset.delete()
    messages.warning(request, "Horário removido da escala com sucesso.")
    return redirect('pagina_escala')


@login_required
@require_POST
def mover_escala(request, escala_id):
    escala = get_object_or_404(EscalaTrabalho, pk=escala_id)
    if not can_manage(request.user, escala):
        return JsonResponse({'error': 'Você pode mover apenas os seus horários.'}, status=403)
    dia = request.POST.get('dia_semana')
    turno = request.POST.get('turno')
    if dia not in [day for day, _ in EscalaTrabalho.DIAS_SEMANA[:5]] or turno not in ('Manhã', 'Tarde'):
        return JsonResponse({'error': 'Escolha um dia útil e o turno da manhã ou tarde.'}, status=400)
    changes = {'dia_semana': dia, 'turno': turno}
    if turno != escala.turno:
        changes['horario_inicio'], changes['horario_fim'] = (time(8), time(12)) if turno == 'Manhã' else (time(14), time(18))
    queryset = EscalaTrabalho.objects.filter(pk=escala.pk)
    if not request.user.is_superuser:
        queryset = queryset.filter(integrante_id=owner_id(request.user))
    if not queryset.update(**changes):
        return JsonResponse({'error': 'O horário mudou. Atualize a página.'}, status=409)
    return JsonResponse({'ok': True})


@login_required
@require_POST
def adicionar_nota_calendario(request):
    titulo = request.POST.get('title', '').strip()
    descricao = request.POST.get('description', '').strip()
    data_nota = request.POST.get('date', '').strip()

    try:
        date.fromisoformat(data_nota)
    except ValueError:
        messages.error(request, "Selecione uma data válida para a nota.")
        return redirect('pagina_escala')

    if not titulo or len(titulo) > 200:
        messages.error(request, "Informe um título para a nota com até 200 caracteres.")
        return redirect('pagina_escala')

    categoria = request.POST.get('category', '')
    if categoria and categoria not in CALENDAR_NOTE_CATEGORIES:
        messages.error(request, "Selecione uma categoria válida para a nota.")
        return redirect('pagina_escala')

    try:
        nota = {
            'id': f'nota-{uuid.uuid4()}',
            'title': titulo,
            'start': data_nota,
            'description': descricao,
        }
        if categoria:
            cor, cor_texto = CALENDAR_NOTE_CATEGORIES[categoria]
            nota.update(category=categoria, backgroundColor=cor, borderColor=cor, textColor=cor_texto)
        if getattr(settings, 'CALENDARIO_NO_BANCO', False):
            NotaCalendario.objects.create(pk=nota['id'], dados=nota)
        else:
            notas = _carregar_notas_calendario()
            notas.append(nota)
            _salvar_notas_calendario(notas)
    except (OSError, json.JSONDecodeError, ValueError):
        logger.exception("Não foi possível salvar a nota do calendário.")
        messages.error(request, "Não foi possível salvar a nota. Tente novamente.")
        return redirect('pagina_escala')

    messages.success(request, "Nota adicionada ao calendário.")
    return redirect('pagina_escala')


@login_required
@require_POST
def deletar_nota_calendario(request, note_id):
    try:
        notas = _carregar_notas_calendario()
        notas_filtradas = [
            nota for nota in notas
            if nota.get('id') != note_id
        ]
        if len(notas_filtradas) == len(notas):
            messages.error(request, "O evento não foi encontrado.")
            return redirect('pagina_escala')
        _salvar_notas_calendario(notas_filtradas)
    except (OSError, json.JSONDecodeError, ValueError):
        logger.exception("Não foi possível excluir a nota %s do calendário.", note_id)
        messages.error(request, "Não foi possível excluir a nota. Tente novamente.")
        return redirect('pagina_escala')

    messages.success(request, "Evento removido do calendário.")
    return redirect('pagina_escala')


@login_required
@require_POST
def editar_nota_calendario(request, note_id):
    titulo = request.POST.get('title', '').strip()
    descricao = request.POST.get('description', '').strip()
    data_nota = request.POST.get('date', '').strip()

    try:
        date.fromisoformat(data_nota)
    except ValueError:
        messages.error(request, "Selecione uma data válida para o evento.")
        return redirect('pagina_escala')

    if not titulo or len(titulo) > 200:
        messages.error(request, "Informe um título com até 200 caracteres.")
        return redirect('pagina_escala')

    try:
        no_banco = getattr(settings, 'CALENDARIO_NO_BANCO', False)
        if no_banco:
            evento = NotaCalendario.objects.filter(pk=note_id).values_list('dados', flat=True).first()
        else:
            eventos = _carregar_notas_calendario()
            evento = next((item for item in eventos if item['id'] == note_id), None)
        if evento is None:
            messages.error(request, "O evento não foi encontrado.")
            return redirect('pagina_escala')
        evento.update({
            'title': titulo,
            'start': data_nota,
            'description': descricao,
        })
        if 'end' in evento:
            evento['end'] = data_nota
        if no_banco:
            if not NotaCalendario.objects.filter(pk=note_id).update(dados=evento):
                messages.error(request, "O evento não foi encontrado.")
                return redirect('pagina_escala')
        else:
            _salvar_notas_calendario(eventos)
    except (OSError, json.JSONDecodeError, ValueError):
        logger.exception("Não foi possível editar o evento %s do calendário.", note_id)
        messages.error(request, "Não foi possível salvar as alterações. Tente novamente.")
        return redirect('pagina_escala')

    messages.success(request, "Evento atualizado no calendário.")
    return redirect('pagina_escala')
