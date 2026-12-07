"""Имена фоновых задач (arq)."""

JOB_SEND_INVITE_EMAIL = "send_invite_email"
JOB_SEND_CONFIRMATION_EMAIL = "send_confirmation_email"
JOB_INDEX_DOCUMENT = "index_document"
JOB_HANDLE_UPDATE = "handle_update"
JOB_TAG_BOT_USER = "tag_bot_user"
JOB_SEND_BROADCAST = "send_broadcast"
JOB_PROCESS_API_REQUEST = "process_api_request"


def broadcast_job_id(broadcast_id: str) -> str:
    """Постоянный id задачи рассылки: повторная постановка не создаёт вторую задачу."""
    return f"broadcast:{broadcast_id}"
