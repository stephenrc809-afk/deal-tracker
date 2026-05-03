import requests
import time
import json
import os
from datetime import datetime

# --- CONFIG ---
DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")
EBAY_APP_ID = os.environ.get("EBAY_APP_ID", "")

# How much below average sold price to alert (0.6 = 40% below average)
DEAL_THRESHOLD = 0.6

# How often to check in seconds
CHECK_INTERVAL = 300  # 5 minutes

# Categories to monitor (None = all general listings)
SEARCH_KEYWORDS = [
    "iphone", "macbook", "playstation", "xbox", "nintendo switch",
    "gpu", "graphics card", "drone", "camera", "laptop", "airpods",
    "ipad", "samsung", "headphones", "tools", "watch"
]

# Already seen items (avoid duplicate alerts)
seen_items = set()


def get_newly_listed(keyword, max_price=500):
    """Search eBay for newly listed items under a price."""
    url = "https://svcs.ebay.com/services/search/FindingService/v1"
    params = {
        "OPERATION-NAME": "findItemsAdvanced",
        "SERVICE-VERSION": "1.0.0",
        "SECURITY-APPNAME": EBAY_APP_ID,
        "RESPONSE-DATA-FORMAT": "JSON",
        "keywords": keyword,
        "sortOrder": "StartTimeNewest",
        "itemFilter(0).name": "MaxPrice",
        "itemFilter(0).value": str(max_price),
        "itemFilter(0).paramName": "Currency",
        "itemFilter(0).paramValue": "USD",
        "itemFilter(1).name": "ListingType",
        "itemFilter(1).value": "FixedPrice",
        "itemFilter(2).name": "Condition",
        "itemFilter(2).value": "Used",
        "paginationInput.entriesPerPage": "10",
    }
    try:
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
        items = (
            data.get("findItemsAdvancedResponse", [{}])[0]
            .get("searchResult", [{}])[0]
            .get("item", [])
        )
        return items
    except Exception as e:
        print(f"Error fetching listings for '{keyword}': {e}")
        return []


def get_avg_sold_price(keyword):
    """Get average sold/completed price for a keyword."""
    url = "https://svcs.ebay.com/services/search/FindingService/v1"
    params = {
        "OPERATION-NAME": "findCompletedItems",
        "SERVICE-VERSION": "1.0.0",
        "SECURITY-APPNAME": EBAY_APP_ID,
        "RESPONSE-DATA-FORMAT": "JSON",
        "keywords": keyword,
        "itemFilter(0).name": "SoldItemsOnly",
        "itemFilter(0).value": "true",
        "itemFilter(1).name": "Condition",
        "itemFilter(1).value": "Used",
        "paginationInput.entriesPerPage": "20",
    }
    try:
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
        items = (
            data.get("findCompletedItemsResponse", [{}])[0]
            .get("searchResult", [{}])[0]
            .get("item", [])
        )
        prices = []
        for item in items:
            try:
                price = float(
                    item["sellingStatus"][0]["currentPrice"][0]["__value__"]
                )
                prices.append(price)
            except Exception:
                continue
        if prices:
            return sum(prices) / len(prices)
        return None
    except Exception as e:
        print(f"Error fetching sold prices for '{keyword}': {e}")
        return None


def send_discord_alert(item_title, listed_price, avg_price, url, keyword):
    """Send a deal alert to Discord."""
    profit_estimate = avg_price - listed_price
    discount_pct = int((1 - listed_price / avg_price) * 100)

    embed = {
        "title": f"Deal Alert: {item_title[:100]}",
        "url": url,
        "color": 3066993,  # green
        "fields": [
            {"name": "Listed Price", "value": f"${listed_price:.2f}", "inline": True},
            {"name": "Avg Sold Price", "value": f"${avg_price:.2f}", "inline": True},
            {"name": "Est. Profit", "value": f"${profit_estimate:.2f} ({discount_pct}% below avg)", "inline": False},
            {"name": "Search Term", "value": keyword, "inline": True},
        ],
        "footer": {"text": f"Found at {datetime.now().strftime('%Y-%m-%d %H:%M')}"},
    }

    payload = {"embeds": [embed]}
    try:
        r = requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=10)
        if r.status_code == 204:
            print(f"Alert sent: {item_title[:60]}")
        else:
            print(f"Discord error {r.status_code}: {r.text}")
    except Exception as e:
        print(f"Failed to send Discord alert: {e}")


def check_deals():
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Checking for deals...")
    found = 0

    for keyword in SEARCH_KEYWORDS:
        items = get_newly_listed(keyword)
        if not items:
            continue

        avg_price = get_avg_sold_price(keyword)
        if not avg_price or avg_price < 10:
            continue

        for item in items:
            try:
                item_id = item["itemId"][0]
                if item_id in seen_items:
                    continue

                title = item["title"][0]
                listed_price = float(
                    item["sellingStatus"][0]["currentPrice"][0]["__value__"]
                )
                item_url = item["viewItemURL"][0]

                if listed_price < avg_price * DEAL_THRESHOLD and listed_price > 5:
                    send_discord_alert(title, listed_price, avg_price, item_url, keyword)
                    seen_items.add(item_id)
                    found += 1

            except Exception as e:
                print(f"Error processing item: {e}")
                continue

        time.sleep(1)  # be polite to the API

    print(f"Done. {found} deal(s) found this run.")


def main():
    print("Deal tracker started.")
    if not EBAY_APP_ID:
        print("ERROR: EBAY_APP_ID environment variable not set.")
        return
    if not DISCORD_WEBHOOK_URL:
        print("ERROR: DISCORD_WEBHOOK_URL environment variable not set.")
        return

    # Run immediately on start
    check_deals()

    # Then on interval
    while True:
        time.sleep(CHECK_INTERVAL)
        check_deals()


if __name__ == "__main__":
    main()
