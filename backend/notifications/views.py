from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .models import Notification
from .services import mark_all_read


@login_required
@require_GET
def inbox(request):
    notes = list(Notification.objects.filter(user=request.user)[:60])
    return render(request, "notifications/list.html", {"notes": notes})


@login_required
@require_POST
def read_all(request):
    mark_all_read(request.user)
    return redirect("notifications:inbox")


@login_required
@require_GET
def open_note(request, pk):
    note = Notification.objects.filter(user=request.user, pk=pk).first()
    if not note:
        return redirect("notifications:inbox")
    if note.read_at is None:
        from django.utils import timezone

        Notification.objects.filter(pk=note.pk).update(read_at=timezone.now())
    if note.url and url_has_allowed_host_and_scheme(note.url, allowed_hosts={request.get_host()}):
        return HttpResponseRedirect(note.url)
    return redirect("notifications:inbox")
