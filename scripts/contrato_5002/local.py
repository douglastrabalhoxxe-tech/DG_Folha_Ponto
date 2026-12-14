"""Verifica somente a instância local de teste, sem proxy nem redirecionamento."""

import json
from http.client import HTTPConnection

from contract import check


def main():
    failed = False
    for path in ("/health", "/live", "/api/v1/system/live", "/ready", "/api/v1/system/ready"):
        connection = HTTPConnection("127.0.0.1", 5002, timeout=5)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            mime = response.headers.get_content_type()
            try:
                body = response.read(4097)
                payload = json.loads(body) if len(body) <= 4096 else None
            except (ValueError, UnicodeError):
                payload = None
            errors = check(response.status, mime, payload, response.headers, ready=path.endswith("/ready"))
            print(path, response.status, errors or "OK")
            failed |= bool(errors)
        finally:
            connection.close()
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
