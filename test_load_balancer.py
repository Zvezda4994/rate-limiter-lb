import socket
import struct
import threading
import time
import unittest

from load_balancer import Backend, LoadBalancer


def start_backend(delay):
    """A backend that counts requests and answers after `delay` seconds."""
    sock = socket.create_server(("127.0.0.1", 0))
    hits = []

    def handle(conn):
        with conn:
            if conn.recv(4096):
                hits.append(1)
                time.sleep(delay)
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")

    def run():
        while True:
            try:
                conn, _ = sock.accept()
            except OSError:
                return
            threading.Thread(target=handle, args=(conn,), daemon=True).start()

    threading.Thread(target=run, daemon=True).start()
    return sock, hits


class ClientHangUp(unittest.TestCase):
    def test_backends_stay_healthy(self):
        servers = [start_backend(delay=0.2) for _ in range(3)]
        for sock, _ in servers:
            self.addCleanup(sock.close)
        backends = [Backend("127.0.0.1", sock.getsockname()[1]) for sock, _ in servers]
        lb = LoadBalancer(backends)

        with socket.create_server(("127.0.0.1", 0)) as front:
            client = socket.create_connection(front.getsockname())
            conn, addr = front.accept()
        client.sendall(b"GET / HTTP/1.1\r\n\r\n")
        handler = threading.Thread(target=lb.handle_client, args=(conn, addr))
        handler.start()
        time.sleep(0.05)
        # linger 0 closes with a reset, so the answer can't be delivered
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        client.close()
        handler.join(timeout=5)

        self.assertEqual([b.healthy for b in backends], [True, True, True])
        self.assertEqual(sum(len(hits) for _, hits in servers), 1)
        self.assertEqual([b.active_connections for b in backends], [0, 0, 0])


if __name__ == "__main__":
    unittest.main()
