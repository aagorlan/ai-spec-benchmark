"""Loopback transport to a single, per-trial Unix socket. No host routing."""
import selectors
import socket
import socketserver


class Connection(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX) as upstream, selectors.DefaultSelector() as sel:
            upstream.connect("/relay/responses.sock")
            sel.register(self.request, selectors.EVENT_READ, upstream)
            sel.register(upstream, selectors.EVENT_READ, self.request)
            try:
                while ready := sel.select(360):
                    for key, _ in ready:
                        block = key.fileobj.recv(65536)
                        if not block:
                            return
                        key.data.sendall(block)
            except OSError:
                return


with socketserver.ThreadingTCPServer(("127.0.0.1", 8787), Connection) as server:
    server.daemon_threads = True
    server.serve_forever()
