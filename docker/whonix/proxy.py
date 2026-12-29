"""CONNECT-only proxy that reaches the Claude API and nothing else. It is the single path that does not use Tor."""
import socket, sys, threading

ALLOW = {"api.anthropic.com", "console.anthropic.com", "platform.claude.com", "claude.ai"}


def pipe(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def serve(c):
    with c:
        head = b""
        while b"\r\n\r\n" not in head and len(head) < 8192:
            chunk = c.recv(4096)
            if not chunk:
                return
            head += chunk
        parts = head.split(b"\r\n", 1)[0].decode("latin1").split()
        host, _, port = (parts[1] if len(parts) > 1 else "").partition(":")
        if not parts or parts[0] != "CONNECT" or host.lower() not in ALLOW or port != "443":
            c.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            return
        try:
            up = socket.create_connection((host, 443), timeout=30)
        except OSError:
            c.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            return
        with up:
            up.settimeout(None)
            c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            t = threading.Thread(target=pipe, args=(up, c), daemon=True)
            t.start()
            pipe(c, up)
            t.join()


if __name__ == "__main__":
    s = socket.create_server(("127.0.0.1", 3128))
    print("[proxy] claude api only, on 127.0.0.1:3128", flush=True)
    while True:
        threading.Thread(target=serve, args=(s.accept()[0],), daemon=True).start()
