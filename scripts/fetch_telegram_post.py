#!/usr/bin/env python3
import requests
import json

url = "https://t.me/navideovidno/99206"
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
}

try:
    response = requests.get(url, headers=headers, timeout=10)
    print(f"Status: {response.status_code}")
    print(f"Content-Type: {response.headers.get('Content-Type', 'N/A')}")
    print("\n=== HTML Content ===")
    print(response.text[:5000])
except Exception as e:
    print(f"Error: {e}")
