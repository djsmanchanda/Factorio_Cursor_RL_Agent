# Path: tools/rcon_client.py
# Purpose: Minimal stdlib-only RCON client for sending console commands to a running Factorio server.

from __future__ import annotations

import argparse
import socket
import struct
import sys

SERVERDATA_AUTH = 3
SERVERDATA_AUTH_RESPONSE = 2
SERVERDATA_EXECCOMMAND = 2
SERVERDATA_RESPONSE_VALUE = 0

_RESPONSE_MARKER = "__FACTORIO_RCON_DONE__"
_RESPONSE_BARRIER = f'/silent-command rcon.print("{_RESPONSE_MARKER}")'


class RconError(RuntimeError):
    pass


class RconClient:
    def __init__(self, host: str, port: int, password: str, timeout: float = 10.0):
        self._sock = socket.create_connection((host, port), timeout=timeout)
        try:
            self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self._next_id = 1
        self._auth(password)

    def _encode_packet(self, packet_type: int, body: str) -> tuple[int, bytes]:
        packet_id = self._next_id
        self._next_id += 1
        payload = struct.pack("<ii", packet_id, packet_type) + body.encode("utf-8") + b"\x00\x00"
        return packet_id, struct.pack("<i", len(payload)) + payload

    def _send_packet(self, packet_type: int, body: str) -> int:
        packet_id, packet = self._encode_packet(packet_type, body)
        self._sock.sendall(packet)
        return packet_id

    def _recv_exact(self, count: int) -> bytes:
        chunks = []
        while count > 0:
            chunk = self._sock.recv(count)
            if not chunk:
                raise RconError("Connection closed by server")
            chunks.append(chunk)
            count -= len(chunk)
        return b"".join(chunks)

    def _recv_raw_packet(self) -> tuple[int, int, bytes]:
        (size,) = struct.unpack("<i", self._recv_exact(4))
        if size < 10:
            raise RconError(f"Malformed RCON packet size {size}")
        data = self._recv_exact(size)
        packet_id, packet_type = struct.unpack("<ii", data[:8])
        return packet_id, packet_type, data[8:-2]

    def _recv_packet(self) -> tuple[int, int, str]:
        packet_id, packet_type, raw = self._recv_raw_packet()
        return packet_id, packet_type, raw.decode("utf-8", errors="replace")

    def _auth(self, password: str) -> None:
        sent_id = self._send_packet(SERVERDATA_AUTH, password)
        packet_id, packet_type, _ = self._recv_packet()
        # Some servers send an empty RESPONSE_VALUE before the auth response.
        if packet_type == SERVERDATA_RESPONSE_VALUE:
            packet_id, packet_type, _ = self._recv_packet()
        if packet_type != SERVERDATA_AUTH_RESPONSE or packet_id != sent_id:
            raise RconError("RCON authentication failed")

    def command(self, text: str) -> str:
        # Factorio rejects incoming RESPONSE_VALUE packets. Pipeline a read-only
        # console command as the wire marker after all fragments of this reply.
        sent_id, request = self._encode_packet(SERVERDATA_EXECCOMMAND, text)
        marker_id, marker = self._encode_packet(SERVERDATA_EXECCOMMAND, _RESPONSE_BARRIER)
        self._sock.sendall(request + marker)
        chunks: list[bytes] = []
        while True:
            packet_id, packet_type, raw = self._recv_raw_packet()
            if packet_id not in (sent_id, marker_id):
                continue
            if packet_type != SERVERDATA_RESPONSE_VALUE:
                raise RconError(f"Unexpected RCON response type {packet_type} for request {packet_id}")
            if packet_id == sent_id:
                chunks.append(raw)
                # The server may hold its small marker behind an unacknowledged
                # reply. Linux QUICKACK is a one-shot hint, renewed after reads.
                if self._sock.family in (socket.AF_INET, socket.AF_INET6) and hasattr(socket, "TCP_QUICKACK"):
                    try:
                        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
                    except OSError:
                        pass
                continue
            if raw.strip() != _RESPONSE_MARKER.encode():
                raise RconError("Factorio RCON response marker did not execute")
            return b"".join(chunks).decode("utf-8", errors="replace")

    def close(self) -> None:
        self._sock.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Send console commands to a Factorio server via RCON.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=27015)
    parser.add_argument("--password", required=True)
    parser.add_argument("commands", nargs="+", help="Console commands to send, in order (e.g. /snapshot)")
    args = parser.parse_args()

    client = RconClient(args.host, args.port, args.password)
    try:
        for command in args.commands:
            response = client.command(command)
            if response.strip():
                print(response.strip())
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
