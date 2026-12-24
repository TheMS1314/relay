import ipaddress
import socket
from urllib.parse import urlparse


def validate_destination_url(value: str, allow_private: bool = True) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Destination URL must use HTTP or HTTPS")
    if allow_private:
        return value
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    for address in addresses:
        resolved = ipaddress.ip_address(address[4][0])
        if resolved.is_private or resolved.is_loopback or resolved.is_link_local or resolved.is_reserved:
            raise ValueError("Destination URL resolves to a private or reserved address")
    return value
