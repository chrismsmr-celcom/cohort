import pytest

from cerbere_cohort.redaction import REDACTED, sanitize_context_payload


def test_redacts_sensitive_object_keys_recursively():
    payload = {
        "project": "alpha",
        "auth_config": {"api_key": "super-secret", "region": "eu"},
        "steps": [{"access_token": "token-value", "action": "deploy"}],
    }
    cleaned, count = sanitize_context_payload(payload)
    assert cleaned["auth_config"]["api_key"] == REDACTED
    assert cleaned["auth_config"]["region"] == "eu"
    assert cleaned["steps"][0]["access_token"] == REDACTED
    assert count == 2


def test_redacts_common_secret_patterns_inside_strings():
    payload = {
        "log": "Authorization: Bearer abcdefghijklmnop "
               "AWS=AKIA1234567890ABCDEF "
               "GitHub=ghp_abcdefghijklmnopqrstuvwxyz123456 "
               "OpenAI=sk-abcdefghijklmnopqrstuvwxyz123456",
        "url": "https://example.test/?access_token=very-secret-value&ok=1",
        "env": "API_KEY=super-secret-value",
    }
    cleaned, count = sanitize_context_payload(payload)
    assert "abcdefghijklmnop" not in cleaned["log"]
    assert "AKIA1234567890ABCDEF" not in cleaned["log"]
    assert "ghp_abcdefghijklmnopqrstuvwxyz123456" not in cleaned["log"]
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in cleaned["log"]
    assert "very-secret-value" not in cleaned["url"]
    assert "super-secret-value" not in cleaned["env"]
    assert count >= 6


def test_redacts_private_key_pem_block():
    pem = "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg...\n-----END PRIVATE KEY-----"
    cleaned, count = sanitize_context_payload({"note": pem})
    assert "MIIEvQIBADANBg" not in cleaned["note"]
    assert REDACTED in cleaned["note"]
    assert count == 1


def test_rejects_excessive_nesting():
    value = {"a": {"b": {"c": "x"}}}
    with pytest.raises(ValueError, match="nesting depth"):
        sanitize_context_payload(value, max_depth=1)


def test_preserves_non_sensitive_values():
    payload = {"task_id": "task-123", "status": "running", "count": 3}
    cleaned, count = sanitize_context_payload(payload)
    assert cleaned == payload
    assert count == 0
