"""NGEN Star authentication and browserless read-only telemetry."""

import base64
import json
import math
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ACCESS = "https://access.ngen.si/api/1.0/auth"
BROKER = "realtime.ngen.si"


class AuthenticationError(RuntimeError):
    """The account or bearer token was rejected."""


class TransportError(RuntimeError):
    """NGEN did not provide a usable response."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def auth(action, credentials=None, token=None):
    headers = {"Accept": "application/json"}
    body = None
    if credentials is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(credentials).encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"{ACCESS}/{action}", data=body, headers=headers, method="POST")
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
            result = json.load(response)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise AuthenticationError(f"NGEN {action} rejected authentication") from None
        raise TransportError(f"NGEN {action}: HTTP {exc.code}") from None
    except (URLError, TimeoutError, ValueError):
        raise RuntimeError(f"NGEN {action}: odgovor ni dosegljiv ali veljaven") from None
    if not isinstance(result, dict):
        raise TypeError("NGEN returned an unexpected login response.")
    return result


def star_asset(session, site):
    token = session.get("token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Račun ni vrnil žetona za prijavo NGEN Star.")
    assets = [
        asset for asset in session.get("assets") or []
        if isinstance(asset, dict) and asset.get("type") == "ngenstar"
    ]
    if not site and len(assets) == 1:
        site = assets[0].get("id")
    for asset in assets:
        if not site or asset.get("id") != site:
            continue
        topic = asset.get("topicBasePath")
        if isinstance(topic, str) and topic and not any(c in topic for c in "+#\0"):
            return token, topic.rstrip("/") + "/", site
    raise ValueError("Select an NGEN Star site from this account")


def number(value):
    if type(value) in (int, float) and math.isfinite(value):
        return value
    return None


def measurements(power, battery):
    gui = power.get("gui")
    if not isinstance(gui, dict):
        raise TypeError("NGEN telemetry is missing expected power fields.")
    pv, home, grid, storage = (number(gui.get(k)) for k in (
        "photovoltaic", "load", "grid", "battery"
    ))
    soc = number(battery.get("soc"))
    if None in (pv, home, grid, storage, soc) or not 0 <= soc <= 100:
        raise RuntimeError("Meritve so nepopolne ali neveljavne.")
    return {
        "solar_production_kw": pv,
        "home_consumption_kw": home,
        "grid_import_kw": max(0, grid),
        "grid_export_kw": max(0, -grid),
        "battery_soc_pct": soc,
        "battery_charge_kw": max(0, -storage),
        "battery_discharge_kw": max(0, storage),
        "direct_solar_to_home_estimate_kw": round(
            max(0, min(home, pv - max(0, -grid) - max(0, -storage))), 3
        ),
    }


REQUIRED_TOPICS = ("power", "battery")
EXTRA_TOPICS = ("battery-extended", "site", "grid", "inverter")

EXTRA_FIELDS = {
    "power": {"inverter": "inverter_power", "load_calculated": "calculated_load_w"},
    "battery": {
        "temperature": "battery_temperature",
        "available_battery_power_charge": "battery_charge_available_w",
        "available_battery_power_discharge": "battery_discharge_available_w",
    },
    "battery-extended": {
        "threshold_soc": "backup_reserve", "maximum_soc": "battery_maximum_soc",
        "minimum_soc": "battery_minimum_soc", "minimum_soc_on_grid": "battery_grid_minimum_soc",
    },
    "site": {
        "import_limit": "site_import_limit", "export_limit": "site_export_limit",
        "export_peakshaving_limit": "feed_in_priority_limit",
    },
    "inverter": {
        "grid_code": "inverter_grid_code", "work_mode": "inverter_work_mode",
        "state": "inverter_state", "system_state": "inverter_system_state",
        "remote_control_active_power": "inverter_remote_power",
    },
}


def extra_measurements(samples):
    """Expose fields only when a fresh numeric value was received."""
    result = {}
    for topic, fields in EXTRA_FIELDS.items():
        sample = samples.get(topic, {})
        for source, key in fields.items():
            value = number(sample.get(source))
            if value is not None:
                result[key] = abs(value) if key == "battery_charge_available_w" else value
    for topic in ("grid", "inverter"):
        phases = samples.get(topic, {}).get("power")
        if isinstance(phases, dict):
            for phase in ("L1", "L2", "L3"):
                value = number(phases.get(phase))
                if value is not None:
                    result[f"{topic}_{phase}_w"] = value
    return result


def read_sample(token, prefix, *, reserve=None, username=None):
    """Read fresh MQTT measurements and optionally confirm a reserve change."""
    import paho.mqtt.client as mqtt

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, transport="websockets")
    client.tls_set_context(ssl.create_default_context())
    client.ws_set_options(path="/ngenstar/")
    client.username_pw_set(token, "1111111111")
    topics = ("battery-extended",) if reserve is not None else REQUIRED_TOPICS + EXTRA_TOPICS
    state_topics = {prefix + "state/" + key: key for key in topics}
    samples = {}
    permitted = set()
    errors = []

    def query(conn, key):
        conn.publish(prefix + "query/" + key, '{"request":true}', qos=1)

    def connected(conn, userdata, flags, reason, properties):
        if reason.is_failure:
            errors.append(f"MQTT je zavrnil povezavo ({reason}).")
            return
        result, _ = conn.subscribe([(topic, 1) for topic in state_topics])
        if result != mqtt.MQTT_ERR_SUCCESS:
            errors.append("Naročanje na meritve MQTT ni uspelo.")

    def subscribed(conn, userdata, mid, reasons, properties):
        permitted.update(key for key, reason in zip(topics, reasons) if not reason.is_failure)
        required = ("battery-extended",) if reserve is not None else REQUIRED_TOPICS
        if not permitted.issuperset(required):
            errors.append("MQTT ni dovolil branja zahtevanih meritev.")
            return
        for key in permitted:
            query(conn, key)

    def received(conn, userdata, message):
        key = state_topics.get(message.topic)
        if key is not None and not message.retain:
            try:
                payload = json.loads(message.payload)
            except ValueError:
                return
            if isinstance(payload, dict):
                samples[key] = payload

    client.on_connect = connected
    client.on_subscribe = subscribed
    client.on_message = received
    client.connect_timeout = 10
    try:
        client.connect(BROKER, 443, keepalive=15)
        deadline = time.monotonic() + 15
        next_query = 0
        command = None
        while time.monotonic() < deadline and not errors:
            if client.loop(timeout=0.25) != mqtt.MQTT_ERR_SUCCESS:
                break
            now = time.monotonic()
            if reserve is None:
                if set(samples).issuperset(REQUIRED_TOPICS):
                    if samples.keys() >= permitted:
                        break
                    deadline = min(deadline, next_query or now + 2)
                    next_query = deadline
                continue
            current = extra_measurements(samples).get("backup_reserve")
            if current == reserve and (command is None or command.is_published()):
                return {"backup_reserve": current}
            if command is None and current is not None:
                payload = json.dumps({
                    "value": reserve, "user": username, "platform": "ngen.mobile.app",
                })
                command = client.publish(prefix + "command/threshold-soc", payload, qos=1, retain=True)
                if command.rc != mqtt.MQTT_ERR_SUCCESS:
                    break
                samples.clear()
            if command is not None and command.is_published() and now >= next_query:
                query(client, "battery-extended")
                next_query = now + 1
    finally:
        client.disconnect()
    if errors:
        raise RuntimeError(errors[0])
    if reserve is not None:
        raise RuntimeError("SG Connect ni potrdil rezervne napolnjenosti baterije.")
    if not samples.keys() >= set(REQUIRED_TOPICS):
        raise RuntimeError("NGEN ni poslal svežih meritev moči in baterije v 15 sekundah.")
    return {**measurements(samples["power"], samples["battery"]), **extra_measurements(samples)}


def refresh_interval(token):
    """Select a refresh delay using the token's expiry, when present."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        expiration = number(claims.get("exp"))
        if expiration is not None:
            return max(1, min(600, expiration - time.time() - 90))
    except (IndexError, ValueError, AttributeError):
        pass
    return 300


class StarClient:
    """Hold only the current session token in memory between updates."""

    def __init__(self, username, password, site):
        self.username = username
        self._password = password
        self.site = site
        self._token = None
        self._topic_prefix = None
        self._refresh_at = 0

    def _login(self):
        session = auth("login", {"username": self.username, "password": self._password})
        if session.get("type") != "legacy":
            raise AuthenticationError("This account did not return an NGEN Star session")
        return star_asset(session, self.site)

    def check_login(self):
        """Check that the configured account can log in and refresh."""
        token, _, self.site = self._login()
        self._set_session(star_asset(auth("refresh", token=token), self.site))
        return self.site

    def _set_session(self, session):
        self._token, self._topic_prefix, self.site = session
        self._refresh_at = time.monotonic() + refresh_interval(self._token)

    def session(self):
        """Return the current or a renewed session."""
        if self._token is None:
            self._set_session(self._login())
        elif time.monotonic() >= self._refresh_at:
            try:
                session = star_asset(auth("refresh", token=self._token), self.site)
            except AuthenticationError:
                session = self._login()
            self._set_session(session)
        return self._token, self._topic_prefix
