import argparse
import contextlib
import ipaddress
import secrets
import socket
import subprocess
import threading
import webbrowser

import uvicorn

from .server import create_app


def address():
    candidates = []
    for iface in ("en0", "en1", "en2"):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            candidates.append(
                subprocess.check_output(
                    ["/usr/sbin/ipconfig", "getifaddr", iface],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                ).strip()
            )
    with contextlib.suppress(OSError):
        candidates.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    for item in candidates:
        with contextlib.suppress(ValueError):
            ip = ipaddress.ip_address(item)
            if ip.is_private and not ip.is_loopback and not ip.is_unspecified:
                return item


def main():
    ap = argparse.ArgumentParser(description="OBD Logger")
    ap.add_argument(
        "--lan", action="store_true", help="iPhone için güvenilir yerel ağda paylaş"
    )
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument(
        "--vehicle", help='rapora yazılacak araç bilgisi, ör. "2015 model, 1.5 dizel"'
    )
    args = ap.parse_args()
    key = secrets.token_urlsafe(32)

    def url(host):
        return f"http://{host}:{args.port}/#{key}"

    local = url("127.0.0.1")
    print("\nOBD Logger  ·  Mac", local, flush=True)
    if args.lan:
        import segno

        ip = address()
        print("HTTP · Sadece güvenilir özel ağ kullanın. QR kodu ve bağlantıyı paylaşmayın.")
        if ip:
            print("iPhone", url(ip))
            segno.make(url(ip), micro=False).terminal(compact=True)
        else:
            print("Mac bağlantısındaki 127.0.0.1 yerine Mac'in Wi-Fi IPv4 adresini yazın.")
    if not args.no_open:
        threading.Timer(1, lambda: webbrowser.open(local)).start()
    uvicorn.run(
        create_app(key, (args.vehicle or "").strip() or None),
        host="0.0.0.0" if args.lan else "127.0.0.1",
        port=args.port,
        access_log=False,
        proxy_headers=False,
        ws_max_size=1024,
        ws_max_queue=2,
    )


if __name__ == "__main__":
    main()
