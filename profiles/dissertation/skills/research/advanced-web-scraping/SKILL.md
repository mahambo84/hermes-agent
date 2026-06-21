---
name: advanced-web-scraping
description: Advanced web scraping with proxy rotation, Cloudflare bypass, and authentication handling for accessing blocked sources
---

# Advanced Web Scraping Skill

## Purpose
Bypass restrictions (Cloudflare, private channels, subscription walls) to access blocked news sources for comprehensive intelligence gathering.

## Techniques
1. **Proxy Rotation**: Multiple IP addresses to avoid blocking
2. **User-Agent Rotation**: Vary browser signatures
3. **Cloudflare Bypass**: Specialized techniques for CF-protected sites
4. **Session Management**: Handle authentication for private channels
5. **Rate Limiting**: Avoid triggering anti-scraping measures

## Implementation
- Use rotating proxy services
- Implement request throttling
- Handle CAPTCHAs when encountered
- Store session cookies for authenticated access
- Respect robots.txt where possible

## Use Cases
- Accessing blocked RSS sources
- Scraping subscription-only content
- Bypassing regional restrictions
- Handling authenticated Telegram channel access