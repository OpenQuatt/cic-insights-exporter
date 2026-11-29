"""Find CiCs on the current private IPv4 network using their local JSON feed."""

import asyncio
import io
import ipaddress
import json
import socket
from http.client import HTTPException, HTTPResponse

from quatt import ImporterError, cic_id_from_feed


PRIVATE_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
MAX_RESPONSE = 16 * 1024
MAX_CONCURRENT = 24
PROBE_TIMEOUT = 0.6
RETRY_TIMEOUT = 1.0


def local_lan():
    try:
        import ifaddr
    except ImportError:
        raise ImporterError("Netwerkdetectie is niet beschikbaar. Vul zelf het IP-adres of de CiC-ID in.") from None

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            # Ask the OS for the default IPv4 source address without sending packets.
            sock.connect(("192.0.2.1", 9))
            source = ipaddress.IPv4Address(sock.getsockname()[0])
        adapters = ifaddr.get_adapters()
    except OSError:
        raise ImporterError("Geen lokaal IPv4-netwerk beschikbaar. Vul zelf het IP-adres of de CiC-ID in.") from None

    if any(source in network for network in PRIVATE_NETWORKS):
        for adapter in adapters:
            for address in adapter.ips:
                if address.ip == str(source):
                    # On large networks keep discovery within the host's /24.
                    return ipaddress.IPv4Network((source, max(24, address.network_prefix)), strict=False), source
    raise ImporterError("Geen lokaal IPv4-netwerk beschikbaar. Vul zelf het IP-adres of de CiC-ID in.")


class BufferedResponse(io.BytesIO):
    def makefile(self, mode):
        return self


def parse_cic_response(raw):
    try:
        with HTTPResponse(BufferedResponse(raw)) as response:
            response.begin()
            if response.status != 200:
                return None
            return cic_id_from_feed(json.loads(response.read()))
    except (HTTPException, OSError, ValueError, RecursionError):
        return None


async def probe_cic(address, available, timeout=PROBE_TIMEOUT):
    async with available:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(str(address), 8080, limit=MAX_RESPONSE), timeout,
            )
            try:
                async with asyncio.timeout(timeout):
                    writer.write(
                        (f"GET /beta/feed/data.json HTTP/1.0\r\nHost: {address}:8080\r\n"
                         "Accept: application/json\r\nConnection: close\r\n\r\n").encode("ascii")
                    )
                    await writer.drain()
                    await reader.readexactly(MAX_RESPONSE + 1)
            except asyncio.IncompleteReadError as response:
                return parse_cic_response(response.partial)
            finally:
                writer.close()
        except OSError:
            pass
    return None


async def scan_lan(network, source):
    addresses = [ip for ip in network.hosts() if ip != source]
    available = asyncio.Semaphore(MAX_CONCURRENT)
    matches = await asyncio.gather(*(probe_cic(ip, available) for ip in addresses))
    if addresses and not any(matches):
        matches = await asyncio.gather(*(probe_cic(ip, available, RETRY_TIMEOUT) for ip in addresses))
    devices = {}
    for address, cic_id in zip(addresses, matches):
        if cic_id:
            devices.setdefault(cic_id.casefold(), {"id": cic_id, "address": str(address)})
    return list(devices.values())


def find_local_cics():
    network, source = local_lan()
    return asyncio.run(scan_lan(network, source))
