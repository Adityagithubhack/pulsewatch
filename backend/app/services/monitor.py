import asyncio
import os
import socket
import struct
import time
from dataclasses import dataclass
from typing import Literal

import httpx

from app.services.url_safety import resolve_public_addresses

Availability = Literal["up", "blocked", "down"]
MAX_ATTEMPTS = 3


@dataclass(slots=True)
class ProbeResult:
    is_up: bool
    availability: Availability
    status_code: int | None
    latency_ms: float | None
    error: str | None


def classify_response(
    status_code: int, expected_status: int
) -> tuple[Availability, str | None]:
    """Translate an HTTP result into an operational state.

    Access-control responses are tracked separately so a remote WAF or rate limit
    does not create a false outage in availability reporting.
    """
    if status_code == expected_status:
        return "up", None
    if status_code in {403, 429}:
        return (
            "blocked",
            f"Remote server blocked or rate-limited the probe (HTTP {status_code})",
        )
    return "down", f"Expected {expected_status}, received {status_code}"


def keyword_matches(body: str, keyword: str, keyword_mode: str) -> bool:
    found = keyword.casefold() in body.casefold()
    return found if keyword_mode == "exists" else not found


async def probe_url(
    url: str,
    method: str,
    expected_status: int,
    timeout_seconds: int,
    keyword: str | None = None,
    keyword_mode: str = "exists",
) -> ProbeResult:
    started = time.perf_counter()
    last_error = "Probe failed"
    headers = {
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        "User-Agent": "PulseWatch/1.0 (+https://github.com/Adityagithubhack/pulsewatch)",
    }

    try:
        parsed = httpx.URL(url)
        await resolve_public_addresses(
            parsed.host, parsed.port or (443 if parsed.scheme == "https" else 80)
        )
    except (OSError, ValueError) as exc:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return ProbeResult(False, "down", None, latency_ms, str(exc)[:500])

    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout_seconds,
        headers=headers,
    ) as client:
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = await client.request(method, url)
                availability, error = classify_response(
                    response.status_code, expected_status
                )

                # Retry only transient upstream failures. Client errors and WAF
                # responses are deterministic and should be reported immediately.
                if (
                    response.status_code >= 500
                    and availability == "down"
                    and attempt < MAX_ATTEMPTS - 1
                ):
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue

                if availability == "up" and keyword:
                    body = response.text[:1_000_000]
                    if not keyword_matches(body, keyword, keyword_mode):
                        availability = "down"
                        error = (
                            f'Keyword "{keyword}" was not found on the page'
                            if keyword_mode == "exists"
                            else f'Keyword "{keyword}" was found on the page'
                        )
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                return ProbeResult(
                    is_up=availability == "up",
                    availability=availability,
                    status_code=response.status_code,
                    latency_ms=latency_ms,
                    error=error,
                )
            except httpx.HTTPError as exc:
                last_error = str(exc)[:500]
                if attempt < MAX_ATTEMPTS - 1:
                    await asyncio.sleep(0.25 * (2**attempt))

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    return ProbeResult(False, "down", None, latency_ms, last_error)


def _icmp_checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\x00"
    total = sum(struct.unpack("!%dH" % (len(data) // 2), data))
    total = (total >> 16) + (total & 0xFFFF)
    total += total >> 16
    return ~total & 0xFFFF


def _ping_once(address: str, timeout_seconds: int) -> float:
    """Send one ICMP echo request; returns round-trip latency in ms."""
    ident = os.getpid() & 0xFFFF
    header = struct.pack("!BBHHH", 8, 0, 0, ident, 1)
    payload = b"pulsewatch-ping"
    checksum = _icmp_checksum(header + payload)
    packet = struct.pack("!BBHHH", 8, 0, checksum, ident, 1) + payload
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    proto = socket.IPPROTO_ICMPV6 if family == socket.AF_INET6 else socket.IPPROTO_ICMP
    started = time.perf_counter()
    with socket.socket(family, socket.SOCK_DGRAM, proto) as sock:
        sock.settimeout(timeout_seconds)
        sock.sendto(packet, (address, 0))
        while True:
            data, _ = sock.recvfrom(2048)
            # IPv4 raw replies include the IP header; ping sockets may not.
            offset = (data[0] & 0x0F) * 4 if family == socket.AF_INET and data[0] >> 4 == 4 else 0
            icmp = data[offset:]
            if len(icmp) >= 8 and icmp[0] == 0:
                return round((time.perf_counter() - started) * 1000, 2)


async def probe_ping(hostname: str, timeout_seconds: int) -> ProbeResult:
    started = time.perf_counter()
    try:
        addresses = await resolve_public_addresses(hostname, 0)
        latency = await asyncio.wait_for(
            asyncio.to_thread(_ping_once, addresses[0], timeout_seconds),
            timeout=timeout_seconds + 1,
        )
        return ProbeResult(True, "up", None, latency, None)
    except PermissionError:
        latency = round((time.perf_counter() - started) * 1000, 2)
        return ProbeResult(
            False, "down", None, latency,
            "ICMP ping is not permitted on this host; use a port monitor instead",
        )
    except (OSError, ValueError, TimeoutError) as exc:
        latency = round((time.perf_counter() - started) * 1000, 2)
        detail = str(exc) or "Ping timed out"
        return ProbeResult(False, "down", None, latency, f"Ping failed: {detail}"[:500])


async def probe_port(hostname: str, port: int, timeout_seconds: int) -> ProbeResult:
    started = time.perf_counter()
    try:
        addresses = await resolve_public_addresses(hostname, port)
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(addresses[0], port), timeout=timeout_seconds
        )
        latency = round((time.perf_counter() - started) * 1000, 2)
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        return ProbeResult(True, "up", None, latency, None)
    except (OSError, ValueError, TimeoutError) as exc:
        latency = round((time.perf_counter() - started) * 1000, 2)
        detail = str(exc) or "Connection timed out"
        return ProbeResult(
            False, "down", None, latency,
            f"Port {port} is not reachable: {detail}"[:500],
        )


async def probe_endpoint(endpoint) -> ProbeResult:
    """Dispatch to the probe that matches the monitor type."""
    monitor_type = getattr(endpoint, "monitor_type", "http") or "http"
    if monitor_type == "ping":
        return await probe_ping(endpoint.url, endpoint.timeout_seconds)
    if monitor_type == "port":
        return await probe_port(
            endpoint.url, endpoint.target_port or 443, endpoint.timeout_seconds
        )
    if monitor_type == "keyword":
        return await probe_url(
            endpoint.url, "GET", endpoint.expected_status,
            endpoint.timeout_seconds, endpoint.keyword, endpoint.keyword_mode,
        )
    return await probe_url(
        endpoint.url, endpoint.method, endpoint.expected_status,
        endpoint.timeout_seconds,
    )
