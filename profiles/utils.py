# profiles/utils.py


def get_user_display_name(user) -> str:
    """Returns the user's display name for UI messages (login notification, etc.).
    Priority: issuer name (if completed) > recipient name > email.
    Both profiles always exist (auto-created by signal) but may not be completed.
    """
    try:
        issuer = user.issuer_profile
        if issuer.is_completed and issuer.name:
            return issuer.name
    except Exception:
        pass

    try:
        recipient = user.recipient_profile
        if recipient.is_completed and recipient.name:
            full = recipient.name
            if recipient.last_name:
                full = f"{full} {recipient.last_name}"
            return full
    except Exception:
        pass

    return user.email or user.username
