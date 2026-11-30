"""Учебный вариант по контракту; требует вымышленных фикстур из requirements.md."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4


def test_last_ticket_has_one_winner(booking_api, event_factory, user_factory):
    event = event_factory(available_seats=1)
    users = (user_factory(), user_factory())
    request_ids = {user.id: str(uuid4()) for user in users}
    start = Barrier(2)

    def reserve(user):
        start.wait(timeout=5)
        return booking_api.reserve(
            event_id=event.id,
            user_id=user.id,
            request_id=request_ids[user.id],
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(reserve, users))

    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(user for user, response in zip(users, responses) if response.status_code == 201)
    winning_response = next(response for response in responses if response.status_code == 201)
    retry = booking_api.reserve(
        event_id=event.id,
        user_id=winner.id,
        request_id=request_ids[winner.id],
    )
    assert retry.status_code == 200
    assert retry.json()["reservation_id"] == winning_response.json()["reservation_id"]
    reservations = booking_api.list_reservations(event.id)
    assert len(reservations) == 1
    assert reservations[0]["user_id"] == winner.id
    assert reservations[0]["reservation_id"] == winning_response.json()["reservation_id"]
    assert booking_api.available_seats(event.id) == 0


def test_retry_returns_same_reservation(booking_api, event_factory, user_factory):
    event = event_factory(available_seats=1)
    user = user_factory()
    request_id = str(uuid4())

    first = booking_api.reserve(event.id, user.id, request_id)
    retry = booking_api.reserve(event.id, user.id, request_id)

    assert first.status_code == 201
    assert retry.status_code == 200
    assert retry.json()["reservation_id"] == first.json()["reservation_id"]
    reservations = booking_api.list_reservations(event.id)
    assert len(reservations) == 1
    assert reservations[0]["user_id"] == user.id
    assert booking_api.available_seats(event.id) == 0
