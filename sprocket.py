"""Send one picture to an HP Sprocket using standard Bluetooth Object Push.

Each call makes exactly one attempt. Nothing here retries, because a retry after
an unclear failure is how duplicate prints happen.
"""
import ctypes
from ctypes import wintypes
import io
import socket
import struct
import uuid

from PIL import Image, ImageOps

PRINT_SIZE = (640, 960)  # 2x3 inch portrait
OBJECT_PUSH = uuid.UUID("00001105-0000-1000-8000-00805f9b34fb")
MAX_PACKET = 8192


class PrintError(Exception):
    """maybe_printed is True when the whole picture may already have arrived."""

    def __init__(self, message, maybe_printed=False):
        super().__init__(message)
        self.maybe_printed = maybe_printed


class _SystemTime(ctypes.Structure):
    _fields_ = [(name, wintypes.WORD) for name in
                ("year", "month", "weekday", "day", "hour", "minute", "second", "ms")]


class _DeviceInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("address", ctypes.c_ulonglong), ("device_class", wintypes.ULONG),
                ("connected", wintypes.BOOL), ("remembered", wintypes.BOOL), ("authenticated", wintypes.BOOL),
                ("last_seen", _SystemTime), ("last_used", _SystemTime), ("name", wintypes.WCHAR * 248)]


class _SearchParams(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("authenticated", wintypes.BOOL), ("remembered", wintypes.BOOL),
                ("unknown", wintypes.BOOL), ("connected", wintypes.BOOL), ("inquiry", wintypes.BOOL),
                ("timeout", ctypes.c_ubyte), ("radio", wintypes.HANDLE)]


def find_printers():
    """Return (name, address) for each Sprocket paired with this PC, on or off."""
    api = ctypes.WinDLL("bthprops.cpl")
    api.BluetoothFindFirstDevice.argtypes = [ctypes.POINTER(_SearchParams), ctypes.POINTER(_DeviceInfo)]
    api.BluetoothFindFirstDevice.restype = wintypes.HANDLE
    api.BluetoothFindNextDevice.argtypes = [wintypes.HANDLE, ctypes.POINTER(_DeviceInfo)]
    api.BluetoothFindDeviceClose.argtypes = [wintypes.HANDLE]
    params = _SearchParams(size=ctypes.sizeof(_SearchParams), authenticated=True)
    info = _DeviceInfo(size=ctypes.sizeof(_DeviceInfo))
    search = api.BluetoothFindFirstDevice(ctypes.byref(params), ctypes.byref(info))
    found = []
    if not search:
        return found
    try:
        while True:
            if "sprocket" in info.name.lower():
                found.append((info.name, f"{info.address:012x}"))
            if not api.BluetoothFindNextDevice(search, ctypes.byref(info)):
                return found
    finally:
        api.BluetoothFindDeviceClose(search)


def prepare(image, fill=True, rotate=0):
    """Return a print-sized RGB image: cropped to fill, or fitted with white borders."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    image = image.convert("RGB")
    if image.width > image.height:
        image = image.rotate(90, expand=True)
    if rotate:
        image = image.rotate(-rotate, expand=True)
    if fill:
        return ImageOps.fit(image, PRINT_SIZE, Image.Resampling.LANCZOS)
    return ImageOps.pad(image, PRINT_SIZE, Image.Resampling.LANCZOS, color="white")


def to_jpeg(image):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=95, subsampling=0)
    return out.getvalue()


def open_bluetooth(address, service=OBJECT_PUSH):
    """Connect to a service by its ID; Windows looks up the channel."""
    sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    sockaddr = struct.pack("<HQ16sI", 32, int(address.replace(":", ""), 16), service.bytes_le, 0)
    ws2 = ctypes.WinDLL("ws2_32")
    ws2.connect.argtypes = [ctypes.c_size_t, ctypes.c_char_p, ctypes.c_int]
    if ws2.connect(sock.fileno(), sockaddr, len(sockaddr)) != 0:
        code = ws2.WSAGetLastError()
        sock.close()
        raise PrintError(f"Could not connect to the Sprocket: {ctypes.FormatError(code)} ({code})")
    return sock


def _read(sock, count):
    data = b""
    while len(data) < count:
        chunk = sock.recv(count - len(data))
        if not chunk:
            raise ConnectionError("the printer closed the connection")
        data += chunk
    return data


def _exchange(sock, packet):
    sock.sendall(packet)
    head = _read(sock, 3)
    length = struct.unpack(">H", head[1:])[0]
    if length < 3:
        raise ConnectionError("the printer sent an invalid reply")
    return head[0], _read(sock, length - 3)


def _packet(opcode, body=b""):
    return struct.pack(">BH", opcode, len(body) + 3) + body


def _header(kind, data):
    return struct.pack(">BH", kind, len(data) + 3) + data


def push(sock, jpeg, name="photo.jpg", progress=None, timeout=60):
    """Transfer one JPEG over a connected socket, once."""
    sock.settimeout(timeout)
    last_sent = False
    try:
        code, body = _exchange(sock, _packet(0x80, struct.pack(">BBH", 0x10, 0, MAX_PACKET)))
        if code != 0xA0:
            raise PrintError(f"The Sprocket refused the connection (code {code:#04x})")
        limit = min(MAX_PACKET, max(255, struct.unpack(">H", body[2:4])[0]))
        extra = body[4:]
        conn = extra[:5] if extra[:1] == b"\xcb" else b""

        headers = (conn + _header(0x01, (name + "\0").encode("utf-16-be"))
                   + _header(0x42, b"image/jpeg\0") + struct.pack(">BI", 0xC3, len(jpeg)))
        sent = 0
        while True:
            room = limit - 3 - len(headers) - 3
            chunk = jpeg[sent:sent + room]
            last = sent + len(chunk) >= len(jpeg)
            packet = _packet(0x82 if last else 0x02, headers + _header(0x49 if last else 0x48, chunk))
            last_sent = last
            code, _ = _exchange(sock, packet)
            sent += len(chunk)
            if code != (0xA0 if last else 0x90):
                raise PrintError(f"The Sprocket rejected the picture (code {code:#04x})")
            if progress:
                progress(sent / len(jpeg))
            if last:
                break
            headers = conn
    except OSError as error:
        raise PrintError(f"Connection problem: {error}", maybe_printed=last_sent) from error
    try:
        sock.settimeout(5)
        _exchange(sock, _packet(0x81, conn))
    except OSError:
        pass  # the picture was already accepted


def print_image(address, image, progress=None):
    """Send an already prepared image to the printer once."""
    jpeg = to_jpeg(image)
    sock = open_bluetooth(address)
    try:
        push(sock, jpeg, progress=progress)
    finally:
        sock.close()
