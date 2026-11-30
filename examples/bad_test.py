"""Иллюстративный фрагмент для ревью. Это не запускаемый автотест."""

import time


def test_vote(page):
    page.goto("https://demo.example.test/vote")
    page.get_by_label("Email").fill("qa@example.test")
    page.get_by_label("Password").fill("example-only")
    page.get_by_role("button", name="Sign in").click()
    time.sleep(5)
    page.get_by_role("button", name="Vote").click()
    page.goto("https://demo.example.test/vote")
    page.get_by_role("button", name="Vote").click()
