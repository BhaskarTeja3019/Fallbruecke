def unread(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from .services import unread_count

    return {"UNREAD_NOTIFICATIONS": unread_count(user)}
