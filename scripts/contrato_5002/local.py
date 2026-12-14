"""Verifica somente a inst?ncia local de teste, sem proxy nem redirecionamento."""

import json
from http.client import HTTPConnection

from contract import check


def main():
    failed = False
    for path in ("/health", "/live"):
        connection = HTTPConnection("127.0.0.1", 5002, timeout=5)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            mime = response.headers.get_content_type()
            try:
                payload = json.loads(response.read(4096))
            except (ValueError, UnicodeError):
                payload = None
            errors = check(response.status, mime, payload, response.headers)
            print(path, response.status, errors or "OK")
            failed |= bool(errors)
        finally:
            connection.close()
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
