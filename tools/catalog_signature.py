#!/usr/bin/env python3
"""Dependency-free RSA-PSS/SHA-256 catalog signature verification.

Signing is intentionally delegated to OpenSSL (see sign_pack_catalog.py).
Verification uses Python's standard library so the app remains compatible
with Python 3.8+ and does not need a crypto package at runtime.

This module implements only the narrow RSA-PSS profile used by OpenLexicon:
SHA-256, MGF1-SHA-256, and a fixed 32-byte salt.
"""
from __future__ import print_function

import base64
import hashlib
import hmac
import os
import re

HASH_LENGTH = 32
PSS_SALT_LENGTH = 32
MAX_CATALOG_BYTES = 2 * 1024 * 1024
MAX_SIGNATURE_BYTES = 16 * 1024
MAX_PUBLIC_KEY_BYTES = 16 * 1024
RSA_MIN_BITS = 2048
RSA_MAX_BITS = 8192
RSA_ENCRYPTION_OID = b"\x2a\x86\x48\x86\xf7\x0d\x01\x01\x01"


def _read_der_tlv(data, offset):
    if offset < 0 or offset + 2 > len(data):
        raise ValueError("Truncated DER value.")
    tag = data[offset]
    first_length = data[offset + 1]
    cursor = offset + 2
    if first_length < 0x80:
        length = first_length
    else:
        count = first_length & 0x7f
        if count == 0 or count > 4 or cursor + count > len(data):
            raise ValueError("Invalid DER length.")
        if data[cursor] == 0:
            raise ValueError("Non-minimal DER length.")
        length = int.from_bytes(data[cursor:cursor + count], "big")
        if length < 0x80:
            raise ValueError("Non-minimal DER length.")
        cursor += count
    end = cursor + length
    if end > len(data):
        raise ValueError("DER value extends beyond the input.")
    return tag, data[cursor:end], end


def _der_integer(value):
    if not value or value[0] & 0x80:
        raise ValueError("RSA public-key INTEGER is empty or negative.")
    if len(value) > 1 and value[0] == 0 and not (value[1] & 0x80):
        raise ValueError("RSA public-key INTEGER is not minimally encoded.")
    return int.from_bytes(value, "big")


def parse_rsa_public_key(pem_bytes):
    """Read an RSA public key in SubjectPublicKeyInfo or PKCS#1 PEM form."""
    if isinstance(pem_bytes, str):
        pem_bytes = pem_bytes.encode("ascii")
    if not isinstance(pem_bytes, bytes) or len(pem_bytes) > MAX_PUBLIC_KEY_BYTES:
        raise ValueError("RSA public key is missing or too large.")
    try:
        text = pem_bytes.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("RSA public key PEM must be ASCII.")

    match = re.search(
        r"-----BEGIN (PUBLIC KEY|RSA PUBLIC KEY)-----\s*(.*?)\s*"
        r"-----END \1-----", text, re.S)
    if not match:
        raise ValueError("Expected PUBLIC KEY or RSA PUBLIC KEY PEM.")
    encoded = re.sub(r"\s+", "", match.group(2))
    try:
        der = base64.b64decode(encoded.encode("ascii"), validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("RSA public key PEM has invalid base64: " + str(exc))

    tag, outer, end = _read_der_tlv(der, 0)
    if tag != 0x30 or end != len(der):
        raise ValueError("RSA public key has an invalid DER sequence.")

    if match.group(1) == "RSA PUBLIC KEY":
        rsa_der = outer
    else:
        tag, algorithm, cursor = _read_der_tlv(outer, 0)
        if tag != 0x30:
            raise ValueError("SubjectPublicKeyInfo has no algorithm sequence.")
        tag, bit_string, cursor = _read_der_tlv(outer, cursor)
        if tag != 0x03 or cursor != len(outer) or not bit_string or bit_string[0] != 0:
            raise ValueError("SubjectPublicKeyInfo has an invalid public-key bit string.")
        alg_tag, oid, alg_cursor = _read_der_tlv(algorithm, 0)
        if alg_tag != 0x06 or oid != RSA_ENCRYPTION_OID:
            raise ValueError("The trusted public key is not an RSA key.")
        if alg_cursor < len(algorithm):
            parameter_tag, parameter_value, alg_cursor = _read_der_tlv(
                algorithm, alg_cursor)
            if (parameter_tag != 0x05 or parameter_value or
                    alg_cursor != len(algorithm)):
                raise ValueError("RSA public-key algorithm parameters are invalid.")
        elif alg_cursor != len(algorithm):
            raise ValueError("RSA public-key algorithm parameters are invalid.")
        rsa_der = bit_string[1:]

    tag, rsa_body, rsa_end = _read_der_tlv(rsa_der, 0)
    if tag != 0x30 or rsa_end != len(rsa_der):
        raise ValueError("RSA public key has an invalid inner sequence.")
    tag, modulus_bytes, cursor = _read_der_tlv(rsa_body, 0)
    if tag != 0x02:
        raise ValueError("RSA public key has no modulus.")
    tag, exponent_bytes, cursor = _read_der_tlv(rsa_body, cursor)
    if tag != 0x02 or cursor != len(rsa_body):
        raise ValueError("RSA public key has no exponent or extra fields.")
    modulus = _der_integer(modulus_bytes)
    exponent = _der_integer(exponent_bytes)
    bits = modulus.bit_length()
    if bits < RSA_MIN_BITS or bits > RSA_MAX_BITS:
        raise ValueError("RSA key size must be between 2048 and 8192 bits.")
    if (modulus <= 0 or modulus % 2 == 0 or
            exponent < 3 or exponent % 2 == 0 or exponent >= modulus):
        raise ValueError("RSA public-key values are invalid.")
    return modulus, exponent


def _mgf1(seed, mask_length):
    output = bytearray()
    counter = 0
    while len(output) < mask_length:
        output.extend(hashlib.sha256(
            seed + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(output[:mask_length])


def rsa_pss_sha256_verify(message, signature, public_key_pem):
    """Verify RSA-PSS/SHA-256 with a fixed 32-byte salt."""
    try:
        modulus, exponent = parse_rsa_public_key(public_key_pem)
        if not isinstance(message, bytes) or not isinstance(signature, bytes):
            return False
        modulus_bits = modulus.bit_length()
        modulus_bytes = (modulus_bits + 7) // 8
        encoded_bits = modulus_bits - 1
        encoded_length = (encoded_bits + 7) // 8
        if len(signature) != modulus_bytes or len(message) > MAX_CATALOG_BYTES:
            return False

        signature_integer = int.from_bytes(signature, "big")
        if signature_integer >= modulus:
            return False
        encoded_integer = pow(signature_integer, exponent, modulus)
        if encoded_integer >= (1 << (8 * encoded_length)):
            return False
        encoded = encoded_integer.to_bytes(encoded_length, "big")

        if encoded_length < HASH_LENGTH + PSS_SALT_LENGTH + 2:
            return False
        if encoded[-1] != 0xbc:
            return False

        database_length = encoded_length - HASH_LENGTH - 1
        masked_database = encoded[:database_length]
        message_hash = encoded[database_length:database_length + HASH_LENGTH]
        unused_bits = 8 * encoded_length - encoded_bits
        if unused_bits and (masked_database[0] >> (8 - unused_bits)):
            return False

        mask = _mgf1(message_hash, database_length)
        database = bytearray(
            left ^ right for left, right in zip(masked_database, mask))
        if unused_bits:
            database[0] &= 0xff >> unused_bits

        padding_length = database_length - PSS_SALT_LENGTH - 1
        if padding_length < 0:
            return False
        if any(database[:padding_length]) or database[padding_length] != 0x01:
            return False
        salt = bytes(database[-PSS_SALT_LENGTH:])
        digest = hashlib.sha256(message).digest()
        expected_hash = hashlib.sha256(
            (b"\x00" * 8) + digest + salt).digest()
        return hmac.compare_digest(message_hash, expected_hash)
    except (ValueError, TypeError, OverflowError):
        return False


def decode_signature_file(signature_bytes):
    """Decode the ASCII base64 sidecar emitted by sign_pack_catalog.py."""
    if not isinstance(signature_bytes, bytes) or len(signature_bytes) > MAX_SIGNATURE_BYTES:
        raise ValueError("Catalog signature file is missing or too large.")
    try:
        encoded = b"".join(signature_bytes.split())
        signature = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("Catalog signature is not valid base64: " + str(exc))
    if not signature:
        raise ValueError("Catalog signature is empty.")
    return signature


def read_verified_catalog_bytes(catalog_path, signature_path, public_key_path):
    """Read and authenticate catalog bytes once, avoiding a verify/read race."""
    paths = (
        (catalog_path, MAX_CATALOG_BYTES, "catalog"),
        (signature_path, MAX_SIGNATURE_BYTES, "signature"),
        (public_key_path, MAX_PUBLIC_KEY_BYTES, "public key")
    )
    for path, maximum, label in paths:
        if not os.path.isfile(path) or os.path.islink(path):
            raise ValueError("Catalog " + label + " file is missing or not a regular file.")
        if os.path.getsize(path) > maximum:
            raise ValueError("Catalog " + label + " file exceeds its size limit.")

    with open(catalog_path, "rb") as handle:
        catalog_bytes = handle.read(MAX_CATALOG_BYTES + 1)
    with open(signature_path, "rb") as handle:
        signature_bytes = handle.read(MAX_SIGNATURE_BYTES + 1)
    with open(public_key_path, "rb") as handle:
        public_key = handle.read(MAX_PUBLIC_KEY_BYTES + 1)

    if len(catalog_bytes) > MAX_CATALOG_BYTES:
        raise ValueError("Catalog catalog file exceeds its size limit.")
    signature = decode_signature_file(signature_bytes)
    if not rsa_pss_sha256_verify(catalog_bytes, signature, public_key):
        raise ValueError("Catalog signature verification failed.")
    return catalog_bytes


def verify_catalog_signature(catalog_path, signature_path, public_key_path):
    """Verify a detached signature against the pinned RSA public key."""
    read_verified_catalog_bytes(catalog_path, signature_path, public_key_path)
    return True
