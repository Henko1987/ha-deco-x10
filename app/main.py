"""Deco X10 Presence: puente Deco -> Home Assistant (MQTT) con interfaz Ingress."""
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

import requests
from flask import Flask, abort, jsonify, request, send_from_directory

from deco_api import DecoClient, norm_mac
from mqtt_publisher import MqttPublisher
from store import Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("main")

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
SETTINGS_PATH = DATA_DIR / "settings.json"
BAND = {"band2_4": "2.4 GHz", "band5": "5 GHz", "band5_2": "5 GHz", "band6": "6 GHz",
        "wired": "Cable"}
NET_LABEL = {"main": "Principal", "guest": "Invitados", "iot": "IoT"}
DEFAULTS = {"deco_host": "", "deco_password": "", "scan_interval": 30, "not_home_delay": 120,
            "discovery_prefix": "homeassistant", "ssid_main": "", "ssid_guest": "", "ssid_iot": ""}


# ---------- ajustes (se piden en el formulario de la app) ----------
def load_settings():
    s = dict(DEFAULTS)
    # options.json solo se lee por compatibilidad con la v1.0; settings.json manda
    for path in (DATA_DIR / "options.json", SETTINGS_PATH):
        try:
            s.update({k: v for k, v in json.loads(path.read_text()).items()
                      if k in DEFAULTS and v is not None})
        except FileNotFoundError:
            pass
        except Exception as exc:
            log.error("No se pudo leer %s: %s", path, exc)
    return s


def save_settings(s):
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(SETTINGS_PATH)


def clean_host(h):
    return re.sub(r"^https?://", "", (h or "").strip()).split("/")[0]


def _int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def normalize(new, current):
    """Valida lo que llega del formulario. Contraseña vacía = mantener la guardada."""
    s = dict(current)
    s["deco_host"] = clean_host(new.get("deco_host", current["deco_host"]))
    if new.get("deco_password"):
        s["deco_password"] = new["deco_password"]
    s["scan_interval"] = _int(new.get("scan_interval"), 10, 600, current["scan_interval"])
    s["not_home_delay"] = _int(new.get("not_home_delay"), 0, 3600, current["not_home_delay"])
    s["discovery_prefix"] = (new.get("discovery_prefix") or "homeassistant").strip().strip("/") or "homeassistant"
    for k in ("ssid_main", "ssid_guest", "ssid_iot"):
        s[k] = (new.get(k) or "").strip()
    if not s["deco_host"]:
        raise ValueError("Introduce la IP del Deco principal.")
    if not s["deco_password"]:
        raise ValueError("Introduce la contraseña de administración del Deco.")
    return s


def ha_tracked_macs():
    """MACs que ya existen como device_tracker en HA (otras integraciones)."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return set()
    try:
        r = requests.get("http://supervisor/core/api/states",
                         headers={"Authorization": f"Bearer {token}"}, timeout=10)
        r.raise_for_status()
        macs = set()
        for s in r.json():
            if s["entity_id"].startswith("device_tracker."):
                a = s.get("attributes", {})
                m = a.get("mac") or a.get("mac_address")
                if m:
                    macs.add(norm_mac(m))
        return macs
    except Exception as exc:
        log.debug("No se pudo consultar states de HA: %s", exc)
        return set()


class Bridge:
    def __init__(self, settings):
        self.settings = settings
        self.store = Store(DATA_DIR / "state.json")
        self.lock = threading.RLock()
        self.live, self.presence, self.external = {}, {}, set()
        self.last_scan, self.error = None, None
        self.deco = None
        self._connect_deco()
        self.mqtt = MqttPublisher(settings["discovery_prefix"], on_connect=self.republish_all)

    @property
    def delay(self):
        return int(self.settings["not_home_delay"])

    @property
    def interval(self):
        return int(self.settings["scan_interval"])

    @property
    def configured(self):
        return bool(self.settings["deco_host"] and self.settings["deco_password"])

    def _connect_deco(self):
        s = self.settings
        self.deco = DecoClient(s["deco_host"], s["deco_password"]) if self.configured else None

    # ---------- ajustes en caliente ----------
    def update_settings(self, new):
        with self.lock:
            s = normalize(new, self.settings)
            prefix_changed = s["discovery_prefix"] != self.settings["discovery_prefix"]
            if prefix_changed:  # limpiar entidades del prefijo antiguo
                for mac, d in self.store.devices.items():
                    if d.get("published"):
                        self.mqtt.remove_discovery(mac)
                self.mqtt.prefix = s["discovery_prefix"]
            self.settings = s
            save_settings(s)
            self._connect_deco()
            self.live.clear()
            if prefix_changed:
                self.republish_all()

    # ---------- utilidades ----------
    def display_name(self, mac):
        d = self.store.devices[mac]
        return d.get("alias") or d.get("name") or mac

    def _network(self, interface):
        label = NET_LABEL.get(interface, interface.capitalize())
        ssid = (self.settings.get(f"ssid_{interface}") or "").strip()
        return ssid or label, label

    def republish_all(self):
        with self.lock:
            for mac, d in self.store.devices.items():
                if d.get("published"):
                    self.mqtt.publish_discovery(mac, self.display_name(mac))
            self._publish_states(time.time())

    # ---------- escaneo ----------
    def scan(self):
        with self.lock:
            if not self.deco:
                self.error = "Falta conectar con el Deco: rellena la pestaña Ajustes."
                return
            try:
                clients = self.deco.get_clients()
                nodes = self.deco.get_nodes()
            except Exception as exc:
                self.error = f"No se pudo leer el Deco: {exc}. Revisa la IP y la contraseña en Ajustes."
                log.error(self.error)
                return
            now, seen = time.time(), set()
            for c in clients:
                mac = c["mac"]
                seen.add(mac)
                c["deco_node"] = nodes.get(c["access_host"], c["access_host"] or "—")
                c["network"], c["network_type"] = self._network(c["interface"])
                c["band"] = BAND.get(c["connection_type"], c["connection_type"] or "—")
                self.live[mac] = c
                self.store.touch(mac, c["name"], c["online"], now)
            for mac, c in self.live.items():  # ya no aparecen en el Deco
                if mac not in seen:
                    c.update(online=False, rx_kBps=0, tx_kBps=0)
            self.external = ha_tracked_macs()
            self.last_scan, self.error = now, None
            self._publish_states(now)

    def _presence(self, mac, online, now):
        p = self.presence.setdefault(mac, {"state": None, "last_online": 0})
        if online:
            p.update(state="home", last_online=now)
        elif p["state"] is None or now - p["last_online"] >= self.delay:
            p["state"] = "not_home"  # debounce: evita falsos "fuera" por ahorro de energía
        return p["state"]

    def _publish_states(self, now):
        for mac, d in self.store.devices.items():
            if not d.get("published"):
                continue
            c = self.live.get(mac, {})
            online = bool(c.get("online"))
            self.mqtt.publish_state(mac, {
                "mac": mac, "presence": self._presence(mac, online, now), "online": online,
                "ip": c.get("ip", ""), "network": c.get("network", "—"),
                "network_type": c.get("network_type", "—"), "band": c.get("band", "—"),
                "deco_node": c.get("deco_node", "—"),
                "rx_kBps": c.get("rx_kBps", 0) if online else 0,
                "tx_kBps": c.get("tx_kBps", 0) if online else 0,
            })

    # ---------- gestión de dispositivos ----------
    def apply(self, items):
        with self.lock:
            for it in items:
                mac = norm_mac(it.get("mac"))
                d = self.store.devices.get(mac)
                if not d:
                    continue
                d["alias"] = (it.get("alias") or "").strip()
                d["selected"] = bool(it.get("selected"))
                d["reviewed"] = True
                if d["selected"]:
                    d["published"] = True
                    self.mqtt.publish_discovery(mac, self.display_name(mac))
                elif d["published"]:
                    d["published"] = False
                    self.mqtt.remove_discovery(mac)
                    self.presence.pop(mac, None)
            self.store.setup_done = True
            self.store.save()
            self._publish_states(time.time())

    def public_settings(self):
        s = {k: v for k, v in self.settings.items() if k != "deco_password"}
        s["has_password"] = bool(self.settings["deco_password"])
        return s

    def snapshot(self):
        with self.lock:
            devices = []
            for mac, d in self.store.devices.items():
                c = self.live.get(mac, {})
                online = bool(c.get("online"))
                devices.append({
                    "mac": mac, "name": self.display_name(mac),
                    "device_name": d.get("name", mac), "alias": d.get("alias", ""),
                    "online": online, "ip": c.get("ip", ""),
                    "network": c.get("network", "—"), "network_type": c.get("network_type", ""),
                    "band": c.get("band", "—"), "deco_node": c.get("deco_node", "—"),
                    "rx_kBps": c.get("rx_kBps", 0) if online else 0,
                    "tx_kBps": c.get("tx_kBps", 0) if online else 0,
                    "selected": d.get("selected", False), "published": d.get("published", False),
                    "external": mac in self.external and not d.get("published"),
                    "reviewed": d.get("reviewed", False), "last_seen": d.get("last_seen", 0),
                    "presence": (self.presence.get(mac) or {}).get("state"),
                })
            return {"configured": self.configured, "setup_done": self.store.setup_done,
                    "devices": devices, "last_scan": self.last_scan, "error": self.error,
                    "mqtt_connected": self.mqtt.connected, "scan_interval": self.interval}


bridge = Bridge(load_settings())
app = Flask(__name__, static_folder="static", static_url_path="/static")


@app.before_request
def only_ingress():
    # Solo el proxy Ingress del Supervisor (o desarrollo local) puede hablar con la app.
    if os.environ.get("DEV") != "1" and request.remote_addr not in ("172.30.32.2", "127.0.0.1"):
        abort(403)


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/api/status")
def api_status():
    return jsonify(bridge.snapshot())


@app.get("/api/settings")
def api_get_settings():
    return jsonify(bridge.public_settings())


@app.post("/api/settings")
def api_save_settings():
    try:
        bridge.update_settings(request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    bridge.scan()  # comprueba enseguida que los datos funcionan
    return jsonify(bridge.snapshot())


@app.post("/api/test")
def api_test():
    b = request.get_json(silent=True) or {}
    host = clean_host(b.get("deco_host"))
    pw = b.get("deco_password") or bridge.settings["deco_password"]
    if not host or not pw:
        return jsonify(ok=False, message="Introduce la IP del Deco y su contraseña.")
    try:
        n = len(DecoClient(host, pw, timeout=8).get_clients())
        return jsonify(ok=True, message=f"Conexión correcta: el Deco informa de {n} dispositivos.")
    except Exception as exc:
        return jsonify(ok=False, message=(
            f"No se pudo conectar ({exc}). Comprueba la IP, la contraseña y que "
            "Home Assistant está en la misma red que el Deco."))


@app.post("/api/rescan")
def api_rescan():
    bridge.scan()
    return jsonify(bridge.snapshot())


@app.post("/api/apply")
def api_apply():
    bridge.apply((request.get_json(silent=True) or {}).get("devices", []))
    return jsonify(bridge.snapshot())


def scan_loop():
    while True:
        try:
            bridge.scan()
        except Exception:
            log.exception("Error inesperado en el escaneo")
        time.sleep(bridge.interval)


if __name__ == "__main__":
    threading.Thread(target=scan_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8099)), threaded=True)
