from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import Http404


def role_required(role: str):
    """Login required, and the user must have this role. Other roles get a 404 (no hint that the page exists)."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.user.role != role:
                raise Http404
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
