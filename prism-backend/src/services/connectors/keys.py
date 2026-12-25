"""RSA key parsing shared by connectors that sign requests (Snowflake, Oracle)."""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey


def load_private_key(pem: str, passphrase: str | None = None) -> RSAPrivateKey:
    """Parse a PEM private key; raise ValueError with a readable reason."""
    try:
        key = serialization.load_pem_private_key(
            pem.strip().encode(), password=passphrase.encode() if passphrase else None
        )
    except (ValueError, TypeError) as exc:
        raise ValueError("Private key is not valid PEM, or its passphrase is wrong") from exc
    if not isinstance(key, RSAPrivateKey):
        raise ValueError("Private key must be an RSA key")
    return key
