"""Иллюстративный вариант после ревью. Фикстуры и login определяет проект."""

from playwright.sync_api import expect


def test_vote(page, base_url, test_user, login):
    page.goto(f"{base_url}/vote")
    login(page, test_user)

    vote_button = page.get_by_role("button", name="Vote")
    expect(vote_button).to_be_enabled()
    vote_button.click()

    expect(page.get_by_text("Vote recorded")).to_be_visible()
