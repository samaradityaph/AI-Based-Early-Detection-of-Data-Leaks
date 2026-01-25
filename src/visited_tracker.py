"""
Visited URL Tracker - Time-based URL deduplication with TTL expiry.
Prevents infinite loops by tracking visited URLs with automatic cleanup.
"""
import logging
import time
import threading
from typing import Dict, Optional
from urllib.parse import urlparse, urlunparse

from . import config

logger = logging.getLogger(__name__)


class VisitedTracker:
    """
    Tracks visited URLs with time-based expiry (TTL).
    
    URLs are stored with timestamps and automatically cleaned up
    when they exceed the configured TTL (default: 30 minutes).
    
    Thread-safe implementation for potential future parallel crawling.
    """
    
    def __init__(self, ttl_seconds: Optional[int] = None):
        """
        Initialize the tracker.
        
        Args:
            ttl_seconds: Time-to-live for URLs in seconds. 
                         Default from config.VISITED_URL_TTL (1800 = 30 min)
        """
        self.ttl = ttl_seconds if ttl_seconds is not None else getattr(
            config, 'VISITED_URL_TTL', 1800
        )
        self._visited: Dict[str, float] = {}  # url -> timestamp
        self._lock = threading.Lock()
        self._domain_counts: Dict[str, int] = {}  # domain -> count
    
    def _normalize_url(self, url: str) -> str:
        """
        Normalize URL for consistent comparison.
        Removes fragments, lowercases, strips trailing slashes.
        """
        try:
            parsed = urlparse(url)
            # Remove fragment, normalize path
            normalized = urlunparse((
                parsed.scheme.lower(),
                parsed.netloc.lower(),
                parsed.path.rstrip('/') or '/',
                parsed.params,
                parsed.query,
                ''  # Remove fragment
            ))
            return normalized
        except Exception:
            return url.lower().rstrip('/')
    
    def _get_domain(self, url: str) -> str:
        """Extract domain from URL."""
        try:
            return urlparse(url).netloc.lower()
        except Exception:
            return url
    
    def _cleanup_expired(self) -> int:
        """
        Remove expired entries. Returns count of removed entries.
        Must be called with lock held.
        """
        current_time = time.time()
        expired = [
            url for url, timestamp in self._visited.items()
            if current_time - timestamp > self.ttl
        ]
        
        for url in expired:
            domain = self._get_domain(url)
            if domain in self._domain_counts:
                self._domain_counts[domain] = max(0, self._domain_counts[domain] - 1)
            del self._visited[url]
        
        if expired:
            logger.debug(f"Cleaned up {len(expired)} expired URLs")
        
        return len(expired)
    
    def add(self, url: str) -> bool:
        """
        Add a URL to the visited set.
        
        Args:
            url: URL to mark as visited
            
        Returns:
            True if newly added, False if already existed
        """
        normalized = self._normalize_url(url)
        
        with self._lock:
            self._cleanup_expired()
            
            if normalized in self._visited:
                # Update timestamp (refresh TTL)
                self._visited[normalized] = time.time()
                return False
            
            self._visited[normalized] = time.time()
            
            # Track domain count
            domain = self._get_domain(normalized)
            self._domain_counts[domain] = self._domain_counts.get(domain, 0) + 1
            
            logger.debug(f"Added to visited: {normalized}")
            return True
    
    def is_visited(self, url: str) -> bool:
        """
        Check if URL has been visited (and is not expired).
        
        Args:
            url: URL to check
            
        Returns:
            True if URL was visited within TTL, False otherwise
        """
        normalized = self._normalize_url(url)
        
        with self._lock:
            self._cleanup_expired()
            return normalized in self._visited
    
    def get_domain_count(self, url: str) -> int:
        """
        Get the number of URLs visited for the given URL's domain.
        
        Args:
            url: URL to extract domain from
            
        Returns:
            Count of visited URLs for that domain
        """
        domain = self._get_domain(url)
        
        with self._lock:
            return self._domain_counts.get(domain, 0)
    
    def get_stats(self) -> Dict[str, any]:
        """Get tracker statistics."""
        with self._lock:
            self._cleanup_expired()
            return {
                'total_visited': len(self._visited),
                'domains': len(self._domain_counts),
                'domain_counts': dict(self._domain_counts),
                'ttl_seconds': self.ttl
            }
    
    def clear(self) -> None:
        """Clear all visited URLs."""
        with self._lock:
            self._visited.clear()
            self._domain_counts.clear()
            logger.info("Visited tracker cleared")
    
    def __len__(self) -> int:
        """Return number of tracked URLs."""
        with self._lock:
            self._cleanup_expired()
            return len(self._visited)
    
    def __contains__(self, url: str) -> bool:
        """Support 'in' operator."""
        return self.is_visited(url)
