#!/usr/bin/env python3
"""Snapshot stock of all 3.5" SATA hard drives on datablocks.dev.

Appends one row per product to data/snapshots.csv and writes the raw
collection feed to data/raw/<UTC date>.json.

Stock counts come from the product page ("60 in stock"); the Shopify JSON
feed only exposes an in-stock boolean.
"""
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request

BASE = "https://datablocks.dev"
COLLECTION = "3-5-inch-hard-drives"
UA = "Mozilla/5.0 (personal stock tracker; low volume, once a day)"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
CSV_PATH = os.path.join(DATA, "snapshots.csv")
FIELDS = ["snapshot_utc", "date_utc", "handle", "sku", "title", "capacity_tb",
          "kind", "price_eur", "available", "stock", "stock_text"]


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print(f"retry {url}: {e}", file=sys.stderr)
            time.sleep(5 * (i + 1))


def all_products():
    out, page = [], 1
    while True:
        d = json.loads(get(f"{BASE}/collections/{COLLECTION}/products.json?limit=250&page={page}"))
        ps = d.get("products", [])
        if not ps:
            return out
        out += ps
        page += 1


def capacity_tb(p):
    for t in p["tags"]:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*TB", t.strip())
        if m:
            return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*TB", p["title"])
    return float(m.group(1)) if m else None


def kind(p):
    tags = {t.lower() for t in p["tags"]}
    title = p["title"].lower()
    if "white label" in tags or "white label" in title:
        return "white_label"
    if "recertified" in tags or "recertified" in title:
        return "recertified"
    return "new"


def is_sata(p):
    tags = {t.lower() for t in p["tags"]}
    title = p["title"].lower()
    return ("sata" in tags or " sata " in f" {title} ") and "sas" not in tags


INV_RE = re.compile(r'class="product__inventory[^"]*"[^>]*>(.*?)</p>', re.S)


def page_stock(handle):
    """Return (stock:int|None, text) parsed from the product page."""
    html = get(f"{BASE}/products/{handle}")
    m = INV_RE.search(html)
    if not m:
        return None, ""
    text = re.sub(r"<!--.*?-->", " ", m.group(1), flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    n = re.search(r"(\d+)\s*(?:in stock|left)", text, re.I)
    return (int(n.group(1)) if n else None), text


def main():
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    os.makedirs(os.path.join(DATA, "raw"), exist_ok=True)
    products = all_products()
    with open(os.path.join(DATA, "raw", f"{now.date()}.json"), "w") as f:
        json.dump(products, f)

    rows = []
    for p in products:
        if not is_sata(p):
            continue
        v = p["variants"][0]
        avail = bool(v.get("available"))
        stock, text = (None, "")
        if avail:
            stock, text = page_stock(p["handle"])
            time.sleep(1)
        else:
            stock = 0
        rows.append({
            "snapshot_utc": now.isoformat().replace("+00:00", "Z"),
            "date_utc": str(now.date()),
            "handle": p["handle"],
            "sku": v.get("sku") or "",
            "title": p["title"],
            "capacity_tb": capacity_tb(p),
            "kind": kind(p),
            "price_eur": v.get("price"),
            "available": int(avail),
            "stock": "" if stock is None else stock,
            "stock_text": text,
        })

    new = not os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerows(rows)
    print(f"{now.isoformat()} wrote {len(rows)} SATA rows "
          f"({sum(r['available'] for r in rows)} in stock) of {len(products)} 3.5\" products")


if __name__ == "__main__":
    main()
