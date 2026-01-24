"""
URL Cache - Deduplication and persistence for discovered URLs.
"""
import json
import logging
from pathlib import Path
from typing import Set
from datetime import datetime, timezone

from . import config

logger = logging.getLogger(__name__)


class URLCache:
    """
    Tracks discovered URLs to avoid re-crawling.
    Persists to disk for continuity across runs.
    """
    
    def __init__(self, cache_file: str = None):
        self.cache_file = Path(cache_file or config.DEDUP_CACHE_FILE)
        self.seen_urls: Set[str] = set()
        self.metadata: dict = {}
        self._load()
    
    def _load(self) -> None:
        """Load cache from disk if exists."""
        try:
            if self.cache_file.exists():
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.seen_urls = set(data.get('urls', []))
                    self.metadata = data.get('metadata', {})
                logger.info(f"Loaded {len(self.seen_urls)} URLs from cache")
        except Exception as e:
            logger.warning(f"Could not load URL cache: {e}")
            self.seen_urls = set()
            self.metadata = {}
    
    def add(self, url: str) -> bool:
        """
        Add URL to cache.
        Returns True if URL was new, False if already seen.
        """
        normalized = self._normalize_url(url)
        if normalized in self.seen_urls:
            return False
        self.seen_urls.add(normalized)
        return True
    
    def is_new(self, url: str) -> bool:
        """Check if URL hasn't been seen before."""
        normalized = self._normalize_url(url)
        return normalized not in self.seen_urls
    
    def _normalize_url(self, url: str) -> str:
        """Normalize URL for deduplication (remove trailing slashes, etc.)."""
        url = url.strip().lower()
        if url.endswith('/'):
            url = url[:-1]
        return url
    
    def save(self) -> None:
        """Persist cache to disk."""
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            data = {
                'metadata': {
                    'last_updated': datetime.now(timezone.utc).isoformat(),
                    'total_urls': len(self.seen_urls),
                },
                'urls': list(self.seen_urls)
            }
            with open(self.cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            logger.info(f"Saved {len(self.seen_urls)} URLs to cache")
        except Exception as e:
            logger.error(f"Failed to save URL cache: {e}")
    
    def clear(self) -> None:
        """Clear the cache."""
        self.seen_urls.clear()
        self.metadata = {}
    
    def __len__(self) -> int:
        return len(self.seen_urls)
    
    def __contains__(self, url: str) -> bool:
        return not self.is_new(url)
