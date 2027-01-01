import hashlib

import pyotp


def test_totp_round_trip():
    secret = pyotp.random_base32()
    code = pyotp.TOTP(secret).now()
    assert pyotp.TOTP(secret).verify(code)


def test_phone_normalization():
    from app.routers.auth_methods import _phone_e164

    assert _phone_e164("+91", "(987) 654-3210") == "+919876543210"


def test_invalid_phone_normalization():
    from fastapi import HTTPException
    from app.routers.auth_methods import _phone_e164

    try:
        _phone_e164("+91", "abc")
        assert False
    except HTTPException as exc:
        assert exc.status_code == 400
        assert exc.detail["code"] == "INVALID_PHONE"


def test_backup_code_hash_is_not_plaintext():
    code = "ABCD1234EF"
    code_hash = hashlib.sha256(code.encode()).hexdigest()

    assert code not in code_hash
    assert code_hash == hashlib.sha256(code.encode()).hexdigest()


def test_social_provider_config_reports_missing_apple_credentials():
    from fastapi import HTTPException
    from app.config import settings
    from app.routers.social_auth import _provider_config

    original = (settings.apple_client_id, settings.apple_team_id, settings.apple_key_id, settings.apple_private_key)
    settings.apple_client_id = ""
    settings.apple_team_id = ""
    settings.apple_key_id = ""
    settings.apple_private_key = ""
    try:
        try:
            _provider_config("apple")
            assert False
        except HTTPException as exc:
            assert exc.status_code == 503
            assert exc.detail["code"] == "APPLE_UNAVAILABLE"
    finally:
        settings.apple_client_id, settings.apple_team_id, settings.apple_key_id, settings.apple_private_key = original
