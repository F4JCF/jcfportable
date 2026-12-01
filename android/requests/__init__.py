"""Petit remplaçant de la bibliothèque « requests » pour la version Android.

Il couvre exactement ce que JCF Portable utilise (get, post, put, request, Session, réponses) avec la
bibliothèque standard urllib et les certificats de « certifi ». Sur PC, c'est la vraie bibliothèque qui sert.
"""
import base64
import json as _json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request

try:
    import certifi
    _CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:  # noqa: BLE001
    _CTX = ssl.create_default_context()


class RequestException(IOError):
    pass


class HTTPError(RequestException):
    def __init__(self, msg, response=None):
        super().__init__(msg)
        self.response = response


class ConnectionError(RequestException):  # noqa: A001
    pass


class Timeout(RequestException):
    pass


class Response:
    def __init__(self, url, status, headers, content):
        self.url = url
        self.status_code = status
        self.headers = headers
        self.content = content
        self.ok = status < 400

    @property
    def text(self):
        return self.content.decode("utf-8", "replace")

    def json(self):
        return _json.loads(self.content.decode("utf-8")) if self.content.strip() else None

    def raise_for_status(self):
        if self.status_code >= 400:
            raise HTTPError(f"{self.status_code} : erreur du serveur pour {self.url}", response=self)

    def iter_content(self, size=65536):
        for i in range(0, len(self.content), size):
            yield self.content[i:i + size]


class Session:
    def __init__(self):
        self.headers = {"User-Agent": "JCFPortable-Android"}
        self.auth = None

    def request(self, method, url, params=None, headers=None, data=None, json=None, timeout=30, auth=None,
                stream=False, **_):
        url = urllib.parse.quote(url, safe=":/?&=%#@+,;~!$*'()[]")   # comme requests : espaces → %20
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        h = dict(self.headers)
        h.update(headers or {})
        body = data
        if json is not None:
            body = _json.dumps(json).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        elif isinstance(body, dict):
            body = urllib.parse.urlencode(body).encode("utf-8")
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        auth = auth or self.auth
        if auth:
            token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode("utf-8")).decode("ascii")
            h["Authorization"] = "Basic " + token
        req = urllib.request.Request(url, data=body, headers=h, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                return Response(r.geturl(), r.status, dict(r.headers), r.read())
        except urllib.error.HTTPError as e:
            return Response(url, e.code, dict(e.headers or {}), e.read() or b"")
        except (socket.timeout, TimeoutError) as e:
            raise Timeout(f"délai dépassé ({url})") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise ConnectionError(f"connexion impossible : {getattr(e, 'reason', e)}") from e

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def put(self, url, **kw):
        return self.request("PUT", url, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)


def request(method, url, **kw):
    return Session().request(method, url, **kw)


def get(url, **kw):
    return request("GET", url, **kw)


def post(url, **kw):
    return request("POST", url, **kw)


def put(url, **kw):
    return request("PUT", url, **kw)
