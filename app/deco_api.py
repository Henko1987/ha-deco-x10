"""Cliente de la API local del TP-Link Deco (login RSA + AES, igual que la app oficial)."""
import base64
import hashlib
import json
import logging
import random
import re
from urllib.parse import quote

import requests
from Crypto.Cipher import AES, PKCS1_v1_5
from Crypto.PublicKey import RSA
from Crypto.Util.Padding import pad, unpad

log = logging.getLogger("deco")


class DecoError(Exception):
    pass


def norm_mac(mac):
    h = re.sub(r"[^0-9a-f]", "", (mac or "").lower())
    if len(h) == 12:
        return ":".join(h[i:i + 2] for i in range(0, 12, 2))
    return (mac or "").lower()


def _b64(text):
    """Deco devuelve los nombres en base64; si no lo fuese, se deja tal cual."""
    if not text:
        return ""
    try:
        return base64.b64decode(text, validate=True).decode("utf-8")
    except Exception:
        return text


def _rsa_encrypt(pub, text):
    key = RSA.construct((int(pub[0], 16), int(pub[1], 16)))
    cipher = PKCS1_v1_5.new(key)
    block = key.size_in_bytes() - 11
    raw = text.encode()
    return "".join(cipher.encrypt(raw[i:i + block]).hex() for i in range(0, len(raw), block))


def _rand_digits(n=16):
    return "".join(random.choices("0123456789", k=n))


class DecoClient:
    def __init__(self, host, password, username="admin", timeout=15):
        self.base = f"http://{host}"
        self.username = username
        self.password = password
        self.timeout = timeout
        self.session = requests.Session()
        self.stok = None

    # ---------- transporte ----------
    def _url(self, path, stok=""):
        return f"{self.base}/cgi-bin/luci/;stok={stok}/{path}"

    def _post_raw(self, path, body, stok=""):
        r = self.session.post(
            self._url(path, stok), data=body, timeout=self.timeout,
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        r.raise_for_status()
        return r.json()

    def _encrypt_body(self, payload, login):
        enc = base64.b64encode(
            AES.new(self._aes_key.encode(), AES.MODE_CBC, self._aes_iv.encode())
            .encrypt(pad(payload.encode(), 16))).decode()
        sign = f"h={self._hash}&s={self._seq + len(enc)}"
        if login:
            sign = f"k={self._aes_key}&i={self._aes_iv}&" + sign
        return f"sign={_rsa_encrypt(self._sign_key, sign)}&data={quote(enc, safe='')}"

    def _decrypt(self, b64data):
        raw = AES.new(self._aes_key.encode(), AES.MODE_CBC, self._aes_iv.encode()).decrypt(
            base64.b64decode(b64data))
        return json.loads(unpad(raw, 16).decode())

    def _post_encrypted(self, path, payload, login=False, stok=""):
        resp = self._post_raw(path, self._encrypt_body(json.dumps(payload), login), stok)
        if "data" not in resp:
            raise DecoError(f"Respuesta inesperada: {resp}")
        out = self._decrypt(resp["data"])
        if out.get("error_code", 0) != 0:
            raise DecoError(f"error_code={out.get('error_code')}")
        return out

    # ---------- sesión ----------
    def login(self):
        self.session.cookies.clear()
        keys = self._post_raw("login?form=keys", "operation=read")
        pw_key = keys["result"]["password"]
        auth = self._post_raw("login?form=auth", "operation=read")
        self._sign_key = auth["result"]["key"]
        self._seq = int(auth["result"]["seq"])
        self._aes_key, self._aes_iv = _rand_digits(), _rand_digits()
        self._hash = hashlib.md5((self.username + self.password).encode()).hexdigest()
        out = self._post_encrypted(
            "login?form=login",
            {"params": {"password": _rsa_encrypt(pw_key, self.password)}, "operation": "login"},
            login=True)
        self.stok = out["result"]["stok"]
        log.info("Sesión iniciada en el Deco")

    def _call(self, path, payload):
        last = None
        for _ in range(2):  # 2º intento = re-login (sesión caducada)
            try:
                if not self.stok:
                    self.login()
                return self._post_encrypted(f"{path}", payload, stok=self.stok)
            except (DecoError, requests.RequestException, ValueError, KeyError) as exc:
                last = exc
                self.stok = None
        raise DecoError(str(last))

    # ---------- datos ----------
    def get_clients(self):
        res = self._call("admin/client?form=client_list",
                         {"operation": "read", "params": {"device_mac": "default"}})
        clients = []
        for c in res["result"].get("client_list", []):
            mac = norm_mac(c.get("mac"))
            name = _b64(c.get("name")) or c.get("ip") or mac
            clients.append({
                "mac": mac,
                "name": name,
                "ip": c.get("ip", ""),
                "online": str(c.get("online")).lower() in ("true", "1"),
                "interface": str(c.get("interface", "main")).lower(),
                "connection_type": str(c.get("connection_type", "")).lower(),
                "access_host": norm_mac(c.get("access_host", "")),
                # El Deco da el throughput actual en kB/s (no la velocidad de enlace PHY)
                "rx_kBps": _num(c.get("down_speed")),
                "tx_kBps": _num(c.get("up_speed")),
            })
        return clients

    def get_nodes(self):
        try:
            res = self._call("admin/device?form=device_list", {"operation": "read"})
            return {norm_mac(d["mac"]): _b64(d.get("custom_nickname") or "") or d.get("device_model", "Deco")
                    for d in res["result"].get("device_list", [])}
        except Exception as exc:
            log.warning("No se pudo leer la lista de nodos: %s", exc)
            return {}


def _num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0
