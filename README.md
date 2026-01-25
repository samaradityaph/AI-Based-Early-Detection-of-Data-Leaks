# Dark Web Crawler

A dockerized Python-based crawler that routes traffic through **VPN → Tor** to access .onion sites, extract content, and analyze keywords.

## Features

- **VPN + Tor Architecture**: Traffic flows through VPN, then Tor for dual-layer anonymity
- **Free VPN Support**: Uses ProtonVPN Free or Windscribe Free (no paid subscription needed)
- **Adaptive Rate Limiting**: Learns rate limit thresholds per domain and proactively rotates circuits
- **Automatic Link Following**: Discovers and crawls links automatically with configurable depth limits
- **Bot Trap Avoidance**: Smart filtering to avoid honeypots, hidden links, and anti-scraper traps
- **Link Checking**: HEAD requests before full crawl to minimize rate limit risk
- **Keyword Extraction**: NLP-based keyword extraction using RAKE algorithm
- **File Detection**: Identifies files with direct download links
- **Structured Output**: JSON output with content, keywords, links, and files

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Crawler   │────▶│     Tor     │────▶│  Gluetun    │────▶ Internet ────▶ .onion
│  (Python)   │     │  (SOCKS5)   │     │ (Free VPN)  │
└─────────────┘     └─────────────┘     └─────────────┘
```

## Quick Start

### 1. Get Free VPN Credentials (ProtonVPN - Recommended)

1. Sign up at [protonvpn.com/free](https://protonvpn.com/free) (completely free)
2. Go to **Account** → **OpenVPN / IKEv2 username**
3. Copy your **OpenVPN username** and **password**

### 2. Configure VPN

Edit `docker-compose.yml` and update:

```yaml
- OPENVPN_USER=your_protonvpn_username
- OPENVPN_PASSWORD=your_protonvpn_password
```

### 3. Add Onion Links

Edit `input/links.txt`:

```
http://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion
http://your-target.onion
```

### 4. Build and Run

```bash
docker-compose up --build
```

### 5. View Results

Results are saved to `output/results.json`

## Input File Format

The `input/links.txt` file stores URLs and learned rate limit data:

```yaml
http://example.onion
  queries_before_ratelimit: 15

http://newsite.onion
  # No data = threshold unknown, will learn
```

Rate limit thresholds are **learned automatically** when rate limits are encountered.

## Output Format

```json
{
  "url": "http://example.onion",
  "status": "success",
  "crawled_at": "2026-01-04T17:00:00Z",
  "response_time_ms": 2340,
  
  "content": {
    "title": "Page Title",
    "text": "Extracted text content...",
    "text_length": 4523
  },
  
  "keywords": {
    "top_keywords": [
      {"keyword": "marketplace", "score": 0.85},
      {"keyword": "security", "score": 0.72}
    ],
    "extraction_method": "rake"
  },
  
  "links": {
    "internal": ["http://example.onion/page1"],
    "external_onion": ["http://other.onion"],
    "clearnet": ["https://example.com"]
  },
  
  "files": {
    "count": 2,
    "items": [
      {
        "type": "pdf",
        "filename": "guide.pdf",
        "download_link": "http://example.onion/files/guide.pdf"
      }
    ]
  }
}
```

## Rate Limit Handling

The crawler uses **adaptive rate limiting**:

1. **Track**: Counts queries per domain on current Tor circuit
2. **Learn**: When rate limited, saves `queries_before_ratelimit` to input file
3. **Predict**: Before reaching threshold, proactively rotates circuit
4. **Buffer**: Rotates `N` queries before threshold (configurable, default: 3)

Example:
- Site rate limits after 15 queries
- Threshold saved: `queries_before_ratelimit: 15`
- Next run: Circuit rotates at query 12 (15 - 3 buffer)

## Configuration

Environment variables (set in `docker-compose.yml`):

| Variable | Default | Description |
|----------|---------|-------------|
| `TOR_PROXY_HOST` | `vpn` | Tor SOCKS5 proxy host |
| `TOR_PROXY_PORT` | `9050` | Tor SOCKS5 proxy port |
| `TOR_CONTROL_PORT` | `9051` | Tor control port |
| `INPUT_FILE` | `/app/input/links.txt` | Input file path |
| `OUTPUT_DIR` | `/app/output` | Output directory |

Edit `src/config.py` for more settings:

```python
ROTATION_BUFFER = 3          # Rotate N queries before threshold
REQUEST_TIMEOUT = 60         # Request timeout in seconds
MAX_RETRIES = 3              # Max retry attempts
DELAY_BETWEEN_REQUESTS = 2   # Delay between requests
TOP_KEYWORDS_COUNT = 20      # Number of keywords to extract
```

### Auto-Crawl Settings

```python
AUTO_FOLLOW_LINKS = True     # Enable automatic link following
MAX_CRAWL_DEPTH = 3          # Maximum link-following depth from seed URLs
MAX_URLS_PER_DOMAIN = 50     # Maximum URLs to crawl per domain
MAX_TOTAL_URLS = 500         # Maximum total URLs to crawl per run
VISITED_URL_TTL = 1800       # 30 minutes - time before URLs can be re-crawled
FOLLOW_EXTERNAL_ONION = True # Follow external .onion links
FOLLOW_CLEARNET = False      # Don't follow clearnet links by default
```

### Bot Trap Avoidance

The crawler automatically filters out suspicious links:
- **Trap URLs**: `/logout`, `/trap`, `/honeypot`, `/wp-admin`, etc.
- **Hidden Links**: CSS `display:none`, off-screen positioning, zero dimensions
- **Suspicious Patterns**: Too many query parameters, suspicious anchor text

## Project Structure

```
├── docker-compose.yml       # Multi-container orchestration
├── Dockerfile.tor           # Tor daemon container
├── Dockerfile.crawler       # Python crawler container
├── requirements.txt         # Python dependencies
├── config/
│   └── torrc                # Tor configuration
├── input/
│   └── links.txt            # Input URLs (updated with rate limit data)
├── output/
│   └── results.json         # Crawl results
├── vpn/
│   ├── client.ovpn          # Your VPN config (you provide)
│   └── README.md            # VPN setup instructions
└── src/
    ├── main.py              # Main orchestrator with auto-crawl
    ├── config.py            # Configuration settings
    ├── input_manager.py     # Input file management
    ├── rate_limit_manager.py # Adaptive rate limiting
    ├── link_checker.py      # Link availability checking
    ├── crawler.py           # HTTP crawler
    ├── parser.py            # Content parser
    ├── keyword_extractor.py # NLP keyword extraction
    ├── visited_tracker.py   # URL deduplication with TTL (NEW)
    └── link_filter.py       # Bot trap avoidance (NEW)
```

## Requirements

- Docker and Docker Compose
- OpenVPN configuration file from your VPN provider

## Legal Disclaimer

⚠️ **This tool is intended for legitimate security research, OSINT, and threat intelligence purposes only.**

Ensure you have proper authorization before crawling any sites. The authors are not responsible for misuse of this tool.

## License

MIT License
