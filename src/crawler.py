"""
Crawler - Main HTTP client for fetching .onion pages through Tor.
"""
import logging
import time
from typing import Optional, Tuple
from dataclasses import dataclass

import requests

from . import config
from .rate_limit_manager import RateLimitManager

logger = logging.getLogger(__name__)


@dataclass
class CrawlResult:
    """Result of crawling a URL."""
    url: str
    success: bool
    status_code: int = 0
    html: str = ""
    headers: dict = None
    response_time_ms: int = 0
    error: str = ""
    rate_limited: bool = False
    
    def __post_init__(self):
        if self.headers is None:
            self.headers = {}


class TorCrawler:
    """
    HTTP crawler that routes through Tor SOCKS5 proxy.
    Integrates with RateLimitManager for adaptive rate limiting.
    """
    
    def __init__(self, rate_limit_manager: Optional[RateLimitManager] = None):
        self.rate_limit_manager = rate_limit_manager
        self.session = requests.Session()
        self.session.proxies = {
            'http': config.TOR_PROXY_URL,
            'https': config.TOR_PROXY_URL,
        }
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        })
    
    def _is_rate_limited(self, response: requests.Response) -> bool:
        """Check if response indicates rate limiting."""
        # Check status code
        if response.status_code in config.RATE_LIMIT_STATUS_CODES:
            return True
        
        # Check response body for rate limit keywords
        try:
            content_lower = response.text.lower()
            for keyword in config.RATE_LIMIT_KEYWORDS:
                if keyword in content_lower:
                    return True
        except:
            pass
        
        return False
    
    def crawl(self, url: str, retry_count: int = 0) -> CrawlResult:
        """
        Fetch a URL through Tor.
        
        Handles:
        - Pre-request circuit rotation check
        - Rate limit detection
        - Retry with backoff
        """
        # Pre-request check for proactive circuit rotation
        if self.rate_limit_manager:
            self.rate_limit_manager.pre_request_check(url)
        
        start_time = time.time()
        
        try:
            response = self.session.get(
                url,
                timeout=config.REQUEST_TIMEOUT,
                allow_redirects=True
            )
            
            response_time_ms = int((time.time() - start_time) * 1000)
            
            # Check for rate limiting
            if self._is_rate_limited(response):
                logger.warning(f"Rate limited on {url}")
                
                if self.rate_limit_manager:
                    self.rate_limit_manager.on_rate_limited(url)
                
                # Retry after circuit rotation
                if retry_count < config.MAX_RETRIES:
                    time.sleep(config.RETRY_DELAY)
                    return self.crawl(url, retry_count + 1)
                
                return CrawlResult(
                    url=url,
                    success=False,
                    status_code=response.status_code,
                    response_time_ms=response_time_ms,
                    rate_limited=True,
                    error="Rate limited after max retries"
                )
            
            # Track successful request
            if self.rate_limit_manager:
                self.rate_limit_manager.post_request(url)
            
            # Check for successful response
            if response.status_code == 200:
                return CrawlResult(
                    url=url,
                    success=True,
                    status_code=response.status_code,
                    html=response.text,
                    headers=dict(response.headers),
                    response_time_ms=response_time_ms
                )
            
            # Other non-200 responses
            return CrawlResult(
                url=url,
                success=False,
                status_code=response.status_code,
                response_time_ms=response_time_ms,
                error=f"HTTP {response.status_code}"
            )
            
        except requests.exceptions.Timeout:
            response_time_ms = int((time.time() - start_time) * 1000)
            logger.warning(f"Timeout crawling {url}")
            
            if retry_count < config.MAX_RETRIES:
                time.sleep(config.RETRY_DELAY)
                return self.crawl(url, retry_count + 1)
            
            return CrawlResult(
                url=url,
                success=False,
                response_time_ms=response_time_ms,
                error="Connection timeout after max retries"
            )
            
        except requests.exceptions.ConnectionError as e:
            response_time_ms = int((time.time() - start_time) * 1000)
            logger.error(f"Connection error crawling {url}: {e}")
            
            return CrawlResult(
                url=url,
                success=False,
                response_time_ms=response_time_ms,
                error=f"Connection error: {str(e)[:100]}"
            )
            
        except Exception as e:
            response_time_ms = int((time.time() - start_time) * 1000)
            logger.error(f"Error crawling {url}: {e}")
            
            return CrawlResult(
                url=url,
                success=False,
                response_time_ms=response_time_ms,
                error=str(e)[:200]
            )
    
    def close(self):
        """Close the session."""
        self.session.close()
