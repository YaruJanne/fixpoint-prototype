"""
FixPoint Embedded MQTT 3.1.1 Broker (Pure Python asyncio)
Supports:
  - Username / password authentication (no hard-coded secrets; loaded from config/.env)
  - Per-topic Access Control Lists (ACLs)
  - QoS 0 and QoS 1 (PUBACK)
  - Retained messages
  - Topic wildcards (+ and #)
  - Last Will and Testament (LWT) on abrupt disconnect (sensor failure test)
  - Live MQTT byte telemetry for Assignment 2 Efficiency evaluation

Note: Native Mosquitto config files are also provided in edge/mosquitto/ so teams
can swap in Mosquitto with zero code changes in clients.
"""
from __future__ import annotations

import asyncio
import logging
import struct
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

log = logging.getLogger("fixpoint.mqtt")


def mqtt_topic_matches(pattern: str, topic: str) -> bool:
    """Match an MQTT subscription filter (+ and #) against a topic string."""
    p_parts = pattern.split("/")
    t_parts = topic.split("/")
    for idx, p in enumerate(p_parts):
        if p == "#":
            return True
        if idx >= len(t_parts):
            return False
        if p != "+" and p != t_parts[idx]:
            return False
    return len(p_parts) == len(t_parts)


def encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length > 0:
            byte |= 0x80
        out.append(byte)
        if length == 0:
            break
    return bytes(out)


async def read_remaining_length(reader: asyncio.StreamReader) -> int:
    multiplier = 1
    value = 0
    for _ in range(4):
        b = await reader.readexactly(1)
        encoded = b[0]
        value += (encoded & 127) * multiplier
        if (encoded & 128) == 0:
            return value
        multiplier *= 128
    raise ValueError("Malformed MQTT remaining length")


def read_utf8(buf: bytes, offset: int) -> Tuple[str, int]:
    (slen,) = struct.unpack_from("!H", buf, offset)
    offset += 2
    val = buf[offset : offset + slen].decode("utf-8", errors="replace")
    return val, offset + slen


def encode_utf8(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


@dataclass
class ClientSession:
    client_id: str
    username: str
    writer: asyncio.StreamWriter
    subscriptions: Dict[str, int] = field(default_factory=dict)
    will_topic: Optional[str] = None
    will_payload: bytes = b""
    will_qos: int = 0
    will_retain: bool = False
    clean_disconnect: bool = False
    connected_at: float = field(default_factory=time.time)


class EmbeddedMQTTBroker:
    def __init__(
        self,
        host: str,
        port: int,
        users: Dict[str, str],
        acls: Dict[str, Dict[str, List[str]]],
    ) -> None:
        self.host = host
        self.port = port
        self.users = users
        self.acls = acls  # {username: {"pub": [...], "sub": [...]}}
        self.sessions: Dict[str, ClientSession] = {}
        self.retained: Dict[str, Tuple[bytes, int]] = {}
        self.server: Optional[asyncio.AbstractServer] = None
        self.next_packet_id = 1
        # Live telemetry for Assignment 2 efficiency reporting
        self.total_rx_bytes = 0
        self.total_tx_bytes = 0
        self.total_messages = 0
        self.auth_failures = 0
        self.acl_denials = 0

    def _allowed(self, username: str, action: str, topic: str) -> bool:
        rules = self.acls.get(username, {}).get(action, [])
        return any(mqtt_topic_matches(pat, topic) for pat in rules)

    def _alloc_pid(self) -> int:
        pid = self.next_packet_id
        self.next_packet_id = (self.next_packet_id % 65535) + 1
        return pid

    def build_publish_packet(
        self, topic: str, payload: bytes, qos: int = 0, retain: bool = False, pid: Optional[int] = None
    ) -> bytes:
        flags = (qos << 1) | (1 if retain else 0)
        header_byte = 0x30 | flags
        body = bytearray(encode_utf8(topic))
        if qos > 0:
            body.extend(struct.pack("!H", pid or self._alloc_pid()))
        body.extend(payload)
        return bytes([header_byte]) + encode_remaining_length(len(body)) + bytes(body)

    async def _send(self, session: ClientSession, packet: bytes) -> None:
        try:
            session.writer.write(packet)
            await session.writer.drain()
            self.total_tx_bytes += len(packet)
        except Exception:
            pass

    async def _dispatch_publish(self, topic: str, payload: bytes, qos: int, retain: bool) -> None:
        self.total_messages += 1
        if retain:
            if len(payload) == 0:
                self.retained.pop(topic, None)
            else:
                self.retained[topic] = (payload, qos)

        for sess in list(self.sessions.values()):
            matched_qos = None
            for sub_filter, sub_qos in sess.subscriptions.items():
                if mqtt_topic_matches(sub_filter, topic):
                    matched_qos = min(qos, sub_qos)
                    break
            if matched_qos is not None:
                pkt = self.build_publish_packet(topic, payload, qos=matched_qos, retain=False)
                await self._send(sess, pkt)

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        session: Optional[ClientSession] = None
        peer = writer.get_extra_info("peername")
        try:
            # First packet MUST be CONNECT (type 1)
            first = await reader.readexactly(1)
            pkt_type = (first[0] >> 4) & 0x0F
            rem_len = await read_remaining_length(reader)
            payload = await reader.readexactly(rem_len)
            self.total_rx_bytes += 1 + len(encode_remaining_length(rem_len)) + rem_len

            if pkt_type != 1:
                writer.close()
                return

            proto_name, off = read_utf8(payload, 0)
            _proto_level = payload[off]
            connect_flags = payload[off + 1]
            _keepalive = struct.unpack_from("!H", payload, off + 2)[0]
            off += 4

            will_flag = bool(connect_flags & 0x04)
            will_qos = (connect_flags >> 3) & 0x03
            will_retain = bool(connect_flags & 0x20)
            pass_flag = bool(connect_flags & 0x40)
            user_flag = bool(connect_flags & 0x80)

            client_id, off = read_utf8(payload, off)
            if not client_id:
                client_id = f"anon-{int(time.time()*1000)}"

            will_topic = None
            will_payload = b""
            if will_flag:
                will_topic, off = read_utf8(payload, off)
                (wlen,) = struct.unpack_from("!H", payload, off)
                off += 2
                will_payload = payload[off : off + wlen]
                off += wlen

            username = ""
            password = ""
            if user_flag:
                username, off = read_utf8(payload, off)
            if pass_flag:
                password, off = read_utf8(payload, off)

            # Authenticate user
            if username not in self.users or self.users[username] != password:
                self.auth_failures += 1
                log.warning("MQTT auth failed for user=%r from %s", username, peer)
                # CONNACK: 0x04 = Bad username or password
                writer.write(b"\x20\x02\x00\x04")
                await writer.drain()
                writer.close()
                return

            session = ClientSession(
                client_id=client_id,
                username=username,
                writer=writer,
                will_topic=will_topic,
                will_payload=will_payload,
                will_qos=will_qos,
                will_retain=will_retain,
            )
            self.sessions[client_id] = session
            # CONNACK accepted (0x00)
            await self._send(session, b"\x20\x02\x00\x00")
            log.info("MQTT connected: client=%s user=%s lwt=%s", client_id, username, will_topic)

            # Main packet loop
            while True:
                hdr = await reader.readexactly(1)
                ptype = (hdr[0] >> 4) & 0x0F
                flags = hdr[0] & 0x0F
                rlen = await read_remaining_length(reader)
                body = await reader.readexactly(rlen) if rlen > 0 else b""
                self.total_rx_bytes += 1 + len(encode_remaining_length(rlen)) + rlen

                if ptype == 3:  # PUBLISH
                    qos = (flags >> 1) & 0x03
                    retain = bool(flags & 0x01)
                    topic, pos = read_utf8(body, 0)
                    pid = None
                    if qos > 0:
                        (pid,) = struct.unpack_from("!H", body, pos)
                        pos += 2
                    msg = body[pos:]
                    if not self._allowed(session.username, "pub", topic):
                        self.acl_denials += 1
                        log.warning("ACL deny PUB user=%s topic=%s", session.username, topic)
                    else:
                        await self._dispatch_publish(topic, msg, qos=qos, retain=retain)
                    if qos == 1 and pid is not None:
                        await self._send(session, b"\x40\x02" + struct.pack("!H", pid))

                elif ptype == 4:  # PUBACK
                    pass

                elif ptype == 8:  # SUBSCRIBE
                    (pid,) = struct.unpack_from("!H", body, 0)
                    pos = 2
                    return_codes = bytearray()
                    newly_subscribed: List[Tuple[str, int]] = []
                    while pos < len(body):
                        t_filter, pos = read_utf8(body, pos)
                        req_qos = body[pos] & 0x03
                        pos += 1
                        if not self._allowed(session.username, "sub", t_filter):
                            self.acl_denials += 1
                            log.warning("ACL deny SUB user=%s topic=%s", session.username, t_filter)
                            return_codes.append(0x80)  # Failure
                        else:
                            granted = min(req_qos, 1)
                            session.subscriptions[t_filter] = granted
                            return_codes.append(granted)
                            newly_subscribed.append((t_filter, granted))
                    suback_body = struct.pack("!H", pid) + bytes(return_codes)
                    suback = b"\x90" + encode_remaining_length(len(suback_body)) + suback_body
                    await self._send(session, suback)
                    # Replay matching retained messages
                    for t_filter, granted in newly_subscribed:
                        for r_topic, (r_payload, r_qos) in list(self.retained.items()):
                            if mqtt_topic_matches(t_filter, r_topic):
                                pkt = self.build_publish_packet(
                                    r_topic, r_payload, qos=min(r_qos, granted), retain=True
                                )
                                await self._send(session, pkt)

                elif ptype == 10:  # UNSUBSCRIBE
                    (pid,) = struct.unpack_from("!H", body, 0)
                    pos = 2
                    while pos < len(body):
                        t_filter, pos = read_utf8(body, pos)
                        session.subscriptions.pop(t_filter, None)
                    await self._send(session, b"\xB0\x02" + struct.pack("!H", pid))

                elif ptype == 12:  # PINGREQ
                    await self._send(session, b"\xD0\x00")

                elif ptype == 14:  # DISCONNECT (clean)
                    session.clean_disconnect = True
                    break

        except (asyncio.IncompleteReadError, ConnectionResetError, BrokenPipeError, OSError):
            pass
        except Exception as exc:
            log.debug("MQTT client error: %s", exc)
        finally:
            if session is not None:
                if self.sessions.get(session.client_id) is session:
                    self.sessions.pop(session.client_id, None)
                # Fire Last Will and Testament (LWT) on unclean disconnect!
                if not session.clean_disconnect and session.will_topic:
                    if self._allowed(session.username, "pub", session.will_topic):
                        log.warning(
                            "MQTT LWT fired for client=%s topic=%s",
                            session.client_id,
                            session.will_topic,
                        )
                        await self._dispatch_publish(
                            session.will_topic,
                            session.will_payload,
                            qos=session.will_qos,
                            retain=session.will_retain,
                        )
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def start(self) -> None:
        self.server = await asyncio.start_server(self.handle_client, self.host, self.port)
        log.info("FixPoint MQTT 3.1.1 broker listening on %s:%d", self.host, self.port)

    async def stop(self) -> None:
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()

    def stats(self) -> dict:
        return {
            "connected_clients": list(self.sessions.keys()),
            "retained_topics": len(self.retained),
            "total_messages": self.total_messages,
            "total_rx_bytes": self.total_rx_bytes,
            "total_tx_bytes": self.total_tx_bytes,
            "auth_failures": self.auth_failures,
            "acl_denials": self.acl_denials,
        }
