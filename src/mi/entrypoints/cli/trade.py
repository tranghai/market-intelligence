"""Compare trade of one commodity group between two years, every number checked against its source. No model is used.

  python -m mi trade "cà phê"                                 # exports, this year against last year
  python -m mi trade "dệt may sang Nhật Bản" --year 2026
  python -m mi trade "sang Hoa Kỳ"                            # all goods to one market
  python -m mi trade "xăng dầu" --imports --year 2025 --against 2024

Exit code 1 when there is nothing to answer with."""
from __future__ import annotations

import argparse
from datetime import date

from mi.entrypoints.mcp_server.gateway import Gateway
from mi.entrypoints.settings import Settings
from mi.research.application.compare_trade import TradeQuestion, compare_trade

ALL_GOODS = {"code": "TOTAL", "name": "Tất cả hàng hóa"}
WORLD = {"code": "WLD", "name": "Thế giới"}


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("text", help="a commodity, a country, or both")
    parser.add_argument("--imports", action="store_true", help="imports instead of exports")
    parser.add_argument("--year", type=int, default=date.today().year)
    parser.add_argument("--against", type=int, help="the year to compare with (default: the year before)")


def run(args: argparse.Namespace, settings: Settings) -> int:
    gateway = Gateway(settings)
    codes = gateway.call("find_codes", text=args.text)
    found = codes["commodities"] + codes["partners"]
    if not found or max(len(codes["commodities"]), len(codes["partners"])) > 1:
        print("Cần một mặt hàng, một nước, hoặc cả hai. Tìm được:",
              ", ".join(f"{c['name']} ({c['code']})" for c in found) or "không có")
        return 1
    commodity = (codes["commodities"] or [ALL_GOODS])[0]
    partner = (codes["partners"] or [WORLD])[0]
    question = TradeQuestion(commodity["code"], commodity["name"], partner["code"], partner["name"],
                             "M" if args.imports else "X", args.year, args.against or args.year - 1)
    answer = compare_trade(gateway, question)
    for title, lines in (("", [c.text for c in answer.claims]), ("Lưu ý", answer.notes), ("Nguồn", answer.sources)):
        if lines:
            print("\n".join(([f"\n{title}:"] if title else []) + [f"- {line}" for line in lines]))
    return 0 if answer.claims else 1
