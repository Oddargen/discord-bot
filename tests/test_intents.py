"""Tests for privileged intent detection."""

from __future__ import annotations

from intents import IntentStatus, build_intents, parse_intent_flags


def test_no_flags_means_no_privileged_intents() -> None:
    assert parse_intent_flags(0) == IntentStatus(members=False, message_content=False)


def test_members_flags_are_detected() -> None:
    assert parse_intent_flags(1 << 14).members is True
    assert parse_intent_flags(1 << 15).members is True


def test_message_content_flags_are_detected() -> None:
    assert parse_intent_flags(1 << 18).message_content is True
    assert parse_intent_flags(1 << 19).message_content is True


def test_flags_are_independent() -> None:
    status = parse_intent_flags((1 << 14) | (1 << 18))
    assert status == IntentStatus(members=True, message_content=True)


def test_build_intents_requests_detected_intents() -> None:
    intents = build_intents(IntentStatus(members=True, message_content=True))
    assert intents.members is True
    assert intents.message_content is True


def test_build_intents_without_detection_stays_unprivileged() -> None:
    intents = build_intents(None)
    assert intents.members is False
    assert intents.message_content is False
