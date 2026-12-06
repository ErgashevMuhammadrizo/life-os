"""Public-only, DNS-pinned HTTPS/HTTP checks with no redirects."""

import asyncio
import ipaddress
import re
import socket
import time
from urllib.parse import urlsplit

import aiohttp
from yarl import URL


def public_ip(value):
    ip = ipaddress.ip_address(value)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return public_ip(str(ip.ipv4_mapped))
        if ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved)


def validate_url(value):
    if len(value) > 500 or any(ord(c) < 33 or c == "\\" for c in value):
        raise ValueError("URL")
    url = urlsplit(value)
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username is not None
    ):
        raise ValueError("URL")
    if url.fragment or url.port not in (None, 80 if url.scheme == "http" else 443):
        raise ValueError("URL")
    host = URL(value).raw_host
    if not host:
        raise ValueError("URL")
    if "%" in host:
        raise ValueError("URL")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        ascii_host = host.encode("idna").decode("ascii")
        if not re.fullmatch(r"[a-zA-Z0-9.-]+", ascii_host) or "." not in ascii_host:
            raise ValueError("URL") from None
        # Reject shorthand numeric IPv4 accepted by some socket implementations.
        try:
            socket.inet_aton(host.rstrip("."))
        except OSError:
            return value
        raise ValueError("URL") from None
    if not public_ip(host):
        raise ValueError("URL")
    return value


class PublicResolver(aiohttp.abc.AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_UNSPEC):
        entries = await asyncio.get_running_loop().getaddrinfo(
            host, port, type=socket.SOCK_STREAM, family=family
        )
        if not entries or any(not public_ip(row[4][0]) for row in entries):
            raise OSError("Public IP required")
        return [
            {
                "hostname": host,
                "host": addr[0],
                "port": port,
                "family": af,
                "proto": proto,
                "flags": socket.AI_NUMERICHOST,
            }
            for af, _, proto, _, addr in entries
        ]

    async def close(self):
        return None


async def check(url):
    started = time.monotonic()
    try:
        validate_url(url)
        connector = aiohttp.TCPConnector(resolver=PublicResolver(), use_dns_cache=False)
        async with aiohttp.ClientSession(
            connector=connector, timeout=aiohttp.ClientTimeout(total=8), trust_env=False
        ) as session:
            async with session.get(url, allow_redirects=False) as response:
                status = response.status
                response.close()
                return (
                    200 <= status < 400,
                    status,
                    round((time.monotonic() - started) * 1000),
                )
    except (ValueError, OSError, TimeoutError, aiohttp.ClientError):
        return False, None, round((time.monotonic() - started) * 1000)
