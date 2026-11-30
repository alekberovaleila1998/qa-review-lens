"""Учебный пример с намеренно слабыми проверками; не запускается без фикстур."""

import time


def test_last_ticket_race_and_retry(booking_api):
    """Два пользователя борются за последнее место; повтор не создаёт новую бронь."""
    event_id = 42

    first = booking_api.reserve(
        event_id=event_id, user_id=1001, request_id="festival-first"
    )
    time.sleep(2)
    second = booking_api.reserve(
        event_id=event_id, user_id=1002, request_id="festival-second"
    )
    retry = booking_api.reserve(
        event_id=event_id, user_id=1001, request_id="festival-first"
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert retry.status_code == 200
