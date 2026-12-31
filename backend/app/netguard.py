"""Penjaga alamat keluar (SSRF): URL yang diisi admin (webhook, konektor) tidak boleh mengarah ke loopback, link-local (termasuk metadata cloud 169.254.169.254),
multicast, atau alamat tak terdefinisi. Alamat jaringan internal (RFC 1918) tetap boleh karena sumber data memang ada di jaringan internal.
Alamat IPv6 yang membungkus IPv4 (::ffff:127.0.0.1, 6to4, Teredo, NAT64) ditolak. Catatan: cek ini saat simpan/kirim; DNS bisa berubah setelahnya (rebinding)."""
import ipaddress
import re
import socket
from urllib.parse import urlsplit


_V4_IN_V6 = ipaddress.ip_network("::/96")      # ::a.b.c.d (IPv4-compatible); ::1 dan :: ditangani sebagai loopback/unspecified
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


def check_url(url: str, what: str = "Alamat") -> str:
    u = (url or "").strip()
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    p = urlsplit(u)
    host = p.hostname
    if not host or p.scheme not in ("http", "https") or p.username or p.password:
        raise ValueError(f"{what} is not valid (use http:// or https://, without user:password@)")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise ValueError(f"{what}: host name not found")
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or (ip in _V4_IN_V6 and int(ip) > 1) or any(ip in n for n in _NAT64)):
            raise ValueError(f"{what}: address {ip} is not allowed (IPv4-in-IPv6 address)")
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise ValueError(f"{what}: address {ip} is not allowed (loopback, link-local, or invalid)")
    return u