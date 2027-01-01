"""A server with three tools, run by test_mcp_gateway.py in a process of its own."""
import os

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("tiny", log_level="WARNING")


@mcp.tool()
def ports(country: str, limit: int = 2) -> list[dict]:
    """Ports of a country."""
    if country == "?":
        raise RuntimeError("không có nước này")
    return [{"name": n, "country": country} for n in ("Cát Lái", "Hải Phòng", "Đà Nẵng")][:limit]


@mcp.tool()
def port(name: str) -> dict | None:
    """One port."""
    return None


@mcp.tool()
def crash() -> str:
    """Ends the server."""
    os._exit(1)


if __name__ == "__main__":
    mcp.run()
