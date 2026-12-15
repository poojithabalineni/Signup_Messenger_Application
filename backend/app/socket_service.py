import hashlib
import json
import socket
import struct
from pathlib import Path


def send_framed_message(sock: socket.socket, payload: dict):
    """Send a JSON payload using a 8-byte length frame for raw TCP compatibility."""
    data = json.dumps(payload).encode("utf-8")
    sock.sendall(struct.pack("!Q", len(data)) + data)


def receive_framed_message(sock: socket.socket) -> dict:
    header = recv_exact(sock, 8)
    if not header:
        raise ConnectionError("Connection closed")
    size = struct.unpack("!Q", header)[0]
    data = recv_exact(sock, size)
    return json.loads(data.decode("utf-8"))


def recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = sock.recv(size - len(chunks))
        if not chunk:
            return bytes(chunks)
        chunks.extend(chunk)
    return bytes(chunks)


def stream_file(sock: socket.socket, path: Path, chunk_size: int = 1024 * 1024):
    digest = hashlib.sha256()
    size = path.stat().st_size
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
            sock.sendall(struct.pack("!I", len(chunk)))
            sock.sendall(chunk)
    sock.sendall(struct.pack("!I", 0))
    return {"file_size": size, "checksum": digest.hexdigest()}

