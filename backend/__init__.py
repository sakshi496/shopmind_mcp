# Try IPv4 addresses first. On networks where IPv6 is broken, each IPv6 attempt
# waits about 20 seconds before IPv4 is tried. IPv6 is still used if it is all there is.
import socket

_getaddrinfo = socket.getaddrinfo


def _ipv4_first(*args, **kwargs):
    return sorted(_getaddrinfo(*args, **kwargs), key=lambda found: found[0] != socket.AF_INET)


socket.getaddrinfo = _ipv4_first
