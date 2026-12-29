"""Check the transfer code against a simulated printer."""
import socket
import struct
import threading
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image
import sprocket


def rx(s, n):
    d = b""
    while len(d) < n:
        c = s.recv(n - len(d))
        if not c: raise EOFError
        d += c
    return d


class FakePrinter(threading.Thread):
    def __init__(self, sock, limit=1024, reject_at=None, drop_on_final=False):
        super().__init__(daemon=True)
        self.s, self.limit, self.reject_at, self.drop = sock, limit, reject_at, drop_on_final
        self.jobs, self.body, self.puts, self.name, self.length, self.biggest = [], b"", 0, None, None, 0

    def run(self):
        try:
            while True:
                op, n = struct.unpack(">BH", rx(self.s, 3)); d = rx(self.s, n - 3)
                if op == 0x80:
                    self.s.sendall(struct.pack(">BHBBHBI", 0xA0, 12, 0x10, 0, self.limit, 0xCB, 7)); continue
                if op == 0x81:
                    self.s.sendall(b"\xa0\0\3"); return
                self.puts += 1; self.biggest = max(self.biggest, n)
                while d:
                    k = d[0]
                    if k >> 6 == 3:
                        if k == 0xC3: self.length = struct.unpack(">I", d[1:5])[0]
                        d = d[5:]; continue
                    m = struct.unpack(">H", d[1:3])[0]
                    if k == 0x01: self.name = d[3:m].decode("utf-16-be")
                    if k in (0x48, 0x49): self.body += d[3:m]
                    d = d[m:]
                if self.puts == self.reject_at:
                    self.s.sendall(b"\xc3\0\3"); continue
                if op == 0x82:
                    self.jobs.append(self.body)
                    if self.drop: self.s.close(); return
                    self.s.sendall(b"\xa0\0\3")
                else: self.s.sendall(b"\x90\0\3")
        except (EOFError, OSError): pass


class Tests(unittest.TestCase):
    def go(self, data, **kw):
        a, b = socket.socketpair(); p = FakePrinter(b, **kw); p.start()
        err = None
        try: sprocket.push(a, data, timeout=5)
        except sprocket.PrintError as e: err = e
        a.close(); p.join(5); b.close(); return p, err

    def test_arrives_once_and_intact(self):
        jpeg = sprocket.to_jpeg(sprocket.prepare(Image.effect_noise((900, 700), 90)))
        for limit in (255, 1024, 8192, 65535):
            p, err = self.go(jpeg, limit=limit)
            self.assertIsNone(err); self.assertEqual(p.jobs, [jpeg])
            self.assertEqual((p.name, p.length), ("photo.jpg\0", len(jpeg)))
            self.assertLessEqual(p.biggest, limit)

    def test_size_boundaries(self):
        for n in range(1, 1200):
            data = bytes(i % 251 for i in range(n)); p, err = self.go(data, limit=255)
            self.assertIsNone(err); self.assertEqual(p.jobs, [data])

    def test_rejection_does_not_retry(self):
        p, err = self.go(b"x" * 5000, reject_at=2)
        self.assertFalse(err.maybe_printed); self.assertEqual((p.puts, p.jobs), (2, []))

    def test_lost_final_reply_warns_and_does_not_retry(self):
        p, err = self.go(b"x" * 5000, drop_on_final=True)
        self.assertTrue(err.maybe_printed); self.assertEqual(len(p.jobs), 1)

    def test_prepare(self):
        for mode in ("RGB", "RGBA", "L", "P", "CMYK"):
            for size in ((3000, 1000), (50, 400)):
                for fill in (True, False):
                    for rot in (0, 90, 180, 270):
                        im = sprocket.prepare(Image.new(mode, size), fill, rot)
                        self.assertEqual((im.size, im.mode), (sprocket.PRINT_SIZE, "RGB"))


if __name__ == "__main__":
    unittest.main()
