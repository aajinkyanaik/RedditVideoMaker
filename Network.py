import socket
from urllib import error, request


class NetworkUnavailableError(RuntimeError):
    pass


def ensure_network(
    timeout: float = 5.0, check_url: str = "https://www.reddit.com/robots.txt"
) -> None:
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=timeout):
            pass
    except OSError as exc:
        raise NetworkUnavailableError("Network access appears to be unavailable.") from exc

    try:
        with request.urlopen(check_url, timeout=timeout):
            return
    except error.HTTPError:
        # An HTTP response still proves that the network route and HTTPS access work.
        return
    except (error.URLError, TimeoutError, OSError) as exc:
        raise NetworkUnavailableError(
            f"Network access is unavailable or HTTPS access to {check_url} failed."
        ) from exc
