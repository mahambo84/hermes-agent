#!/usr/bin/env python3
import requests
from bs4 import BeautifulSoup
import json

url = "https://www.aljazeera.com/features/2026/5/17/is-christian-zionism-in-the-us-on-a-decline?traffic_source=rss"

try:
    headers = {
        'User-Agent': 'Mozilla/5.0 (compatible; HermesAgent/1.0)'
    }
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()
    
    soup = BeautifulSoup(response.text, 'html.parser')
    
    # Extract title
    title_tag = soup.find('h1') or soup.find('title')
    title = title_tag.get_text(strip=True) if title_tag else "Is Christian Zionism in the US on a decline?"
    
    # Extract main content - look for article body
    content_selectors = [
        'article', '.article-body', '.content', '.post-content', 
        'div.article', 'section.content'
    ]
    content_div = None
    for selector in content_selectors:
        div = soup.find(selector)
        if div and len(div.get_text(strip=True)) > 100:
            content_div = div
            break
    
    if not content_div:
        # Fallback to first large text block
        for tag in ['div', 'section']:
            for class_name in soup.find_all(tag):
                text = class_name.get_text(strip=True)
                if len(text) > 100:
                    content_div = class_name
                    break
            if content_div:
                break
    
    content_parts = []
    if content_div:
        for p in content_div.find_all('p')[:8]:
            text = p.get_text(strip=True)
            if len(text) > 30:
                content_parts.append(text)
    
    content = ' '.join(content_parts)[:2500]
    
    # Extract paragraphs for citations
    citation_items = []
    if content_div:
        for i, p in enumerate(content_div.find_all('p')[:10]):
            text = p.get_text(strip=True)
            if len(text) > 30:
                citation_items.append({
                    "source_url": url,
                    "text": text
                })
    
    print(json.dumps({
        "title": title,
        "content": content,
        "citations": citation_items[:10]
    }, indent=2))
    
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
