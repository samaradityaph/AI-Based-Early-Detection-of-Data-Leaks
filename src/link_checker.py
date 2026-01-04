"""
Link Checker - Verify onion link availability before full crawl.
"""
import logging
from typing import Tuple
from dataclasses import dataclass
from enum import Enum

import requests

from . import config

logger = logging.getLogger(__name__)


class LinkStatus(Enum):
    """Status of a link check."""
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    ERROR = "error"


@dataclass
class LinkCheckResult:
    """Result of a link check."""
    url: str
    status: LinkStatus
    status_code: int = 0
    error: str = ""
    response_time_ms: int = 0


class LinkChecker:
    """
    Checks link availability using HEAD requests through Tor.
    Uses minimal bandwidth to reduce rate limit risk.
    """
    
    def __init__(self):
        self.session = requests.Session()
        self.session.proxies = {
            'http': config.TOR_PROXY_URL,
            'https': config.TOR_PROXY_URL,
        }
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0',
        })
    
    def check(self, url: str, timeout: int = 30) -> LinkCheckResult:
        """
        Check if a URL is available using HEAD request.
        
        HEAD request only fetches headers, minimizing bandwidth
        and reducing rate limit risk.
        """
        import time
        start_time = time.time()
        
        try:
            # Use HEAD request for minimal data transfer
            response = self.session.head(
                url,
                timeout=timeout,
                allow_redirects=True
            )
            
            response_time_ms = int((time.time() - start_time) * 1000)
            status_code = response.status_code
            
            # Check for rate limiting
            if status_code in config.RATE_LIMIT_STATUS_CODES:
                return LinkCheckResult(
                    url=url,
                    status=LinkStatus.RATE_LIMITED,
                    status_code=status_code,
                    response_time_ms=response_time_ms
                )
            
            # Check for success
            if 200 <= status_code < 400:
                return LinkCheckResult(
                    url=url,
                    status=LinkStatus.AVAILABLE,
                    status_code=status_code,
                    response_time_ms=response_time_ms
                )
            
            # Other status codes
            return LinkCheckResult(
                url=url,
                status=LinkStatus.UNAVAILABLE,
                status_code=status_code,
                response_time_ms=response_time_ms
            )
            
        except requests.exceptions.Timeout:
            response_time_ms = int((time.time() - start_time) * 1000)
            return LinkCheckResult(
                url=url,
                status=LinkStatus.TIMEOUT,
                error="Connection timeout",
                response_time_ms=response_time_ms
            )
            
        except requests.exceptions.ConnectionError as e:
            response_time_ms = int((time.time() - start_time) * 1000)
            return LinkCheckResult(
                url=url,
                status=LinkStatus.UNAVAILABLE,
                error=f"Connection error: {str(e)[:100]}",
                response_time_ms=response_time_ms
            )
            
        except Exception as e:
            response_time_ms = int((time.time() - start_time) * 1000)
            logger.error(f"Link check error for {url}: {e}")
            return LinkCheckResult(
                url=url,
                status=LinkStatus.ERROR,
                error=str(e)[:200],
                response_time_ms=response_time_ms
            )
    
    def close(self):
        """Close the session."""
        self.session.close()
