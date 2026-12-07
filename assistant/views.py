"""Assistant views — chat interface for the AI BI assistant."""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from assistant.engine import answer_question, get_history, remember, SUGGESTIONS
from dashboard.views import _get_current_store


@login_required
def chat(request):
    store = _get_current_store(request)
    ctx = {
        'store': store,
        'suggestions': SUGGESTIONS,
        'history': get_history(request.user.id),
    }
    return render(request, 'assistant/chat.html', ctx)


@csrf_exempt
@login_required
def ask(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    import json
    body = json.loads(request.body or '{}')
    q = (body.get('question') or '').strip()
    if not q:
        return JsonResponse({'error': 'Empty question'}, status=400)
    store = _get_current_store(request)
    if not store:
        return JsonResponse({'error': 'No store configured'}, status=400)
    ans = answer_question(q, store)
    remember(request.user.id, 'user', q)
    remember(request.user.id, 'assistant', ans.text)
    return JsonResponse({
        'answer': ans.text,
        'intent': ans.intent,
        'data': ans.data,
        'suggestions': ans.suggestions,
    })
