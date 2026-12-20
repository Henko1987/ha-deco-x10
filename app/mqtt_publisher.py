"""Publica entidades en Home Assistant mediante MQTT Discovery."""
import json
import logging
import os
import time

import paho.mqtt.client as mqtt
import requests

log = logging.getLogger("mqtt")
STATUS_TOPIC = "deco_x10/bridge/status"


def _supervisor_mqtt():
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return None
    for _ in range(10):
        try:
            r = requests.get("http://supervisor/services/mqtt",
                             headers={"Authorization": f"Bearer {token}"}, timeout=10)
            r.raise_for_status()
            return r.json()["data"]
        except Exception as exc:
            log.warning("Esperando al servicio MQTT del Supervisor: %s", exc)
            time.sleep(5)
    return None


class MqttPublisher:
    def __init__(self, discovery_prefix, on_connect=None):
        self.prefix = discovery_prefix.strip("/")
        self.on_connect_cb = on_connect
        self.connected = False
        self.client = None
        creds = _supervisor_mqtt()
        if not creds:
            log.warning("MQTT no disponible: la app funciona pero no publica en Home Assistant")
            return
        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="deco_x10_presence")
        except AttributeError:  # paho-mqtt 1.x
            self.client = mqtt.Client(client_id="deco_x10_presence")
        self.client.username_pw_set(creds.get("username"), creds.get("password"))
        if creds.get("ssl"):
            self.client.tls_set()
        self.client.will_set(STATUS_TOPIC, "offline", retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.reconnect_delay_set(min_delay=2, max_delay=60)
        self.client.connect_async(creds["host"], int(creds["port"]))
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, rc, *args):
        if rc != 0:
            log.error("Conexión MQTT rechazada: %s", rc)
            return
        self.connected = True
        log.info("MQTT conectado")
        client.publish(STATUS_TOPIC, "online", retain=True)
        if self.on_connect_cb:
            self.on_connect_cb()

    def _on_disconnect(self, *args):
        self.connected = False
        log.warning("MQTT desconectado")

    # ---------- helpers ----------
    @staticmethod
    def _m12(mac):
        return mac.replace(":", "")

    def _topic(self, component, mac, obj):
        return f"{self.prefix}/{component}/deco_x10_{self._m12(mac)}/{obj}/config"

    def state_topic(self, mac):
        return f"deco_x10/{self._m12(mac)}/state"

    def _entities(self, mac, name):
        m12 = self._m12(mac)
        st = self.state_topic(mac)
        device = {"identifiers": [f"deco_x10_{m12}"], "name": name,
                  "manufacturer": "TP-Link", "model": "Cliente de red (Deco X10)"}

        def cfg(obj, **kw):
            base = {"unique_id": f"deco_x10_{m12}_{obj}", "device": device,
                    "availability_topic": STATUS_TOPIC, "state_topic": st}
            base.update(kw)
            return base

        speed = {"device_class": "data_rate", "unit_of_measurement": "kB/s",
                 "state_class": "measurement"}
        return [
            ("device_tracker", "presence", cfg(
                "presence", name=None, value_template="{{ value_json.presence }}",
                payload_home="home", payload_not_home="not_home", source_type="router",
                json_attributes_topic=st, icon="mdi:cellphone-wireless")),
            ("binary_sensor", "link", cfg(
                "link", name="Enlace", device_class="connectivity",
                value_template="{{ 'ON' if value_json.online else 'OFF' }}")),
            ("sensor", "network", cfg(
                "network", name="Red", icon="mdi:wifi",
                value_template="{{ value_json.network }}")),
            ("sensor", "connection", cfg(
                "connection", name="Conexión", icon="mdi:access-point",
                value_template="{{ value_json.band }}")),
            ("sensor", "deco_node", cfg(
                "deco_node", name="Nodo Deco", icon="mdi:router-wireless",
                value_template="{{ value_json.deco_node }}")),
            ("sensor", "rx", cfg(
                "rx", name="Recepción (RX)", icon="mdi:download",
                value_template="{{ value_json.rx_kBps }}", **speed)),
            ("sensor", "tx", cfg(
                "tx", name="Transmisión (TX)", icon="mdi:upload",
                value_template="{{ value_json.tx_kBps }}", **speed)),
            ("sensor", "ip", cfg(
                "ip", name="IP", icon="mdi:ip-network", entity_category="diagnostic",
                value_template="{{ value_json.ip }}")),
        ]

    # ---------- API pública ----------
    def publish_discovery(self, mac, name):
        if not self.client:
            return
        for component, obj, config in self._entities(mac, name):
            self.client.publish(self._topic(component, mac, obj), json.dumps(config), retain=True)

    def remove_discovery(self, mac):
        if not self.client:
            return
        for component, obj, _ in self._entities(mac, ""):
            self.client.publish(self._topic(component, mac, obj), "", retain=True)
        self.client.publish(self.state_topic(mac), "", retain=True)

    def publish_state(self, mac, payload):
        if self.client:
            self.client.publish(self.state_topic(mac), json.dumps(payload), retain=True)
