"""Sirve docs/ en esta PC para probar el complemento antes de publicarlo."""
import functools, http.server, pathlib

class Manejador(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

carpeta = str(pathlib.Path(__file__).parent / "docs")
http.server.ThreadingHTTPServer(("127.0.0.1", 7777), functools.partial(Manejador, directory=carpeta)).serve_forever()
