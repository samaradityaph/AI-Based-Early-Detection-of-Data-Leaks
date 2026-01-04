"""
Configuration settings for the Dark Web Crawler.
"""
import os

# Tor Proxy Settings
TOR_PROXY_HOST = os.getenv('TOR_PROXY_HOST', 'vpn')
TOR_PROXY_PORT = int(os.getenv('TOR_PROXY_PORT', '9050'))
TOR_CONTROL_PORT = int(os.getenv('TOR_CONTROL_PORT', '9051'))
TOR_CONTROL_PASSWORD = os.getenv('TOR_CONTROL_PASSWORD', 'crawler_password')

# Tor SOCKS5 Proxy URL
TOR_PROXY_URL = f"socks5h://{TOR_PROXY_HOST}:{TOR_PROXY_PORT}"

# Rate Limit Settings
ROTATION_BUFFER = 3  # Rotate circuit N queries before threshold
DEFAULT_RATE_LIMIT_THRESHOLD = 0  # 0 = unknown, will learn

# Request Settings
REQUEST_TIMEOUT = 60  # seconds
MAX_RETRIES = 3
RETRY_DELAY = 5  # seconds
DELAY_BETWEEN_REQUESTS = 2  # seconds

# File Detection Patterns
FILE_EXTENSIONS = {
    'document': ['pdf', 'doc', 'docx', 'txt', 'rtf', 'odt', 'xls', 'xlsx', 'ppt', 'pptx'],
    'archive': ['zip', 'rar', '7z', 'tar', 'gz', 'bz2', 'xz'],
    'image': ['png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp', 'svg', 'ico'],
    'audio': ['mp3', 'wav', 'ogg', 'flac', 'm4a'],
    'video': ['mp4', 'mkv', 'avi', 'webm', 'mov', 'wmv'],
    'code': ['py', 'js', 'json', 'xml', 'html', 'css', 'sql', 'sh', 'bat'],
    'data': ['csv', 'db', 'sqlite', 'dump', 'bak'],
}

# Flatten for quick lookup
ALL_FILE_EXTENSIONS = set()
for exts in FILE_EXTENSIONS.values():
    ALL_FILE_EXTENSIONS.update(exts)

# Keyword Extraction Settings
TOP_KEYWORDS_COUNT = 20
MIN_KEYWORD_LENGTH = 3

# Paths
INPUT_FILE = os.getenv('INPUT_FILE', '/app/input/links.txt')
OUTPUT_DIR = os.getenv('OUTPUT_DIR', '/app/output')

# Rate Limit Detection Patterns
RATE_LIMIT_STATUS_CODES = [429, 503, 529]
RATE_LIMIT_KEYWORDS = [
    'rate limit',
    'too many requests',
    'slow down',
    'try again later',
    'temporarily blocked',
    'access denied',
]
