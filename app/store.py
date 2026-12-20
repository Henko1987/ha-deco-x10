"""Persistencia simple en /data (sobrevive a reinicios y actualizaciones)."""
import json
import logging
import threading
import time
from pathlib import Path

log = logging.getLogger("store")


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.setup_done = False
        self.devices = {}  # mac -> dict
        self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text())
            self.setup_done = bool(data.get("setup_done"))
            self.devices = data.get("devices", {})
        except FileNotFoundError:
            pass
        except Exception as exc:  # fichero corrupto: empezamos de cero
            log.error("No se pudo leer %s: %s", self.path, exc)

    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(
                {"setup_done": self.setup_done, "devices": self.devices}, indent=1))
            tmp.replace(self.path)

    def touch(self, mac, name, online, now=None):
        """Registra/actualiza un dispositivo visto en el Deco. Devuelve True si es nuevo."""
        now = now or time.time()
        with self.lock:
            d = self.devices.get(mac)
            is_new = d is None
            if is_new:
                d = {"mac": mac, "alias": "", "selected": False, "published": False,
                     "reviewed": False, "first_seen": now, "last_seen": 0}
                self.devices[mac] = d
            d["name"] = name
            if online:
                d["last_seen"] = now
            if is_new:
                self.save()
            return is_new
