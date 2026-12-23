#!/usr/bin/env python3
"""Tiny standard-library server for the OpenLexicon prototype."""
from http.server import SimpleHTTPRequestHandler, HTTPServer
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)

class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

if __name__ == "__main__":
    print("OpenLexicon: http://127.0.0.1:8000/app/")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
