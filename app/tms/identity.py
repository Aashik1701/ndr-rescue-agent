import hashlib
import json


def compact(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def tenant_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def operation_id(key: str, awb: str, ndr: str, action: str, payload: dict) -> str:
    canonical = compact([tenant_hash(key), awb, ndr, action, payload])
    return hashlib.sha256(canonical.encode()).hexdigest()
