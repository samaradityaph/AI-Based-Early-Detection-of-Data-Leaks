"""
Search Engine - Adapters for dark web search engines.
"""
import logging
import time
import re
from typing import List, Optional
from urllib.parse import urljoin, quote_plus
from abc import ABC, abstractmethod

from bs4 import BeautifulSoup

from . import config
from .crawler import TorCrawler

logger = logging.getLogger(__name__)


class SearchEngine(ABC):
    """Base class for dark web search engine adapters."""
    
    @abstractmethod
    def search(self, query: str) -> List[str]:
        """
        Execute search and return list of .onion URLs.
        
        Args:
            query: Search query string
            
        Returns:
            List of discovered .onion URLs
        """
        raise NotImplementedError
    
    @abstractmethod
    def get_name(self) -> str:
        """Return the search engine name."""
        raise NotImplementedError


class AhmiaAdapter(SearchEngine):
    """
    Ahmia search engine adapter.
    Ahmia is a search engine for .onion services.
    """
    
    def __init__(self, crawler: TorCrawler):
        self.crawler = crawler
        self.config = config.SEARCH_ENGINES.get('ahmia', {})
        self.base_url = self.config.get(
            'base_url', 
            'http://juhanurmihxlp77nkq76byazcldy2hlmovfu2epvl5ankdibsot4csyd.onion'
        )
        self.search_path = self.config.get('search_path', '/search/?q={}')
        self.result_selector = self.config.get('result_selector', '.result a')
        self.rate_limit_delay = self.config.get('rate_limit_delay', 5)
    
    def get_name(self) -> str:
        return "Ahmia"
    
    def search(self, query: str) -> List[str]:
        """
        Search Ahmia and return discovered .onion URLs.
        
        Args:
            query: Search query string
            
        Returns:
            List of .onion URLs found in search results
        """
        encoded_query = quote_plus(query)
        search_url = self.base_url + self.search_path.format(encoded_query)
        
        logger.info(f"[{self.get_name()}] Searching: '{query}'")
        
        try:
            result = self.crawler.crawl(search_url)
            
            if not result.success:
                logger.warning(f"[{self.get_name()}] Search failed: {result.error}")
                return []
            
            # Parse the search results page
            urls = self._parse_results(result.html)
            logger.info(f"[{self.get_name()}] Found {len(urls)} URLs for '{query}'")
            
            return urls
            
        except Exception as e:
            logger.error(f"[{self.get_name()}] Search error: {e}")
            return []
    
    def _parse_results(self, html: str) -> List[str]:
        """
        Parse Ahmia search results HTML to extract .onion URLs.
        """
        urls = []
        seen = set()
        
        try:
            soup = BeautifulSoup(html, 'lxml')
        except Exception:
            soup = BeautifulSoup(html, 'html.parser')
        
        # Try multiple selectors for robustness
        selectors = [
            self.result_selector,
            '.result a[href]',
            '.searchResults a[href]',
            'a[href*=".onion"]',
            'h4 a[href]',
        ]
        
        for selector in selectors:
            try:
                links = soup.select(selector)
                for link in links:
                    href = link.get('href', '')
                    if self._is_valid_onion(href):
                        normalized = self._normalize_url(href)
                        if normalized and normalized not in seen:
                            seen.add(normalized)
                            urls.append(normalized)
            except Exception as e:
                logger.debug(f"Selector {selector} failed: {e}")
                continue
        
        # Also search for any .onion URLs in the text
        onion_pattern = r'https?://[a-z2-7]{16,56}\.onion[^\s<>"\']*'
        for match in re.finditer(onion_pattern, html, re.IGNORECASE):
            url = match.group(0)
            normalized = self._normalize_url(url)
            if normalized and normalized not in seen:
                seen.add(normalized)
                urls.append(normalized)
        
        return urls[:config.MAX_SEARCH_RESULTS_PER_QUERY]
    
    def _is_valid_onion(self, url: str) -> bool:
        """Check if URL is a valid .onion address."""
        if not url:
            return False
        url_lower = url.lower()
        return '.onion' in url_lower and url_lower.startswith('http')
    
    def _normalize_url(self, url: str) -> Optional[str]:
        """Normalize URL for consistency."""
        url = url.strip()
        # Remove trailing slashes for consistency
        while url.endswith('/'):
            url = url[:-1]
        return url if url else None


class SearchOrchestrator:
    """
    Coordinates searches across multiple search engines.
    Handles rate limiting and result aggregation.
    """
    
    def __init__(self, crawler: TorCrawler):
        self.crawler = crawler
        self.engines: List[SearchEngine] = []
        
        # Initialize configured search engines
        if 'ahmia' in config.SEARCH_ENGINES:
            self.engines.append(AhmiaAdapter(crawler))
        
        logger.info(f"Initialized {len(self.engines)} search engine(s)")
    
    def discover_urls(self, queries: List[str]) -> List[str]:
        """
        Run searches across all engines and aggregate results.
        
        Args:
            queries: List of search query strings
            
        Returns:
            Deduplicated list of discovered .onion URLs
        """
        all_urls = []
        seen = set()
        
        for engine in self.engines:
            for query in queries:
                try:
                    urls = engine.search(query)
                    
                    for url in urls:
                        if url not in seen:
                            seen.add(url)
                            all_urls.append(url)
                    
                    # Rate limit between searches
                    delay = config.DELAY_BETWEEN_SEARCHES
                    logger.debug(f"Waiting {delay}s before next search...")
                    time.sleep(delay)
                    
                except Exception as e:
                    logger.error(f"Error with {engine.get_name()}: {e}")
                    continue
        
        logger.info(f"Discovery complete: {len(all_urls)} unique URLs found")
        return all_urls
    
    def search_single(self, query: str, engine_name: str = None) -> List[str]:
        """
        Run a single search on a specific engine.
        
        Args:
            query: Search query
            engine_name: Optional engine name, uses default if not specified
            
        Returns:
            List of discovered URLs
        """
        engine_name = engine_name or config.DEFAULT_SEARCH_ENGINE
        
        for engine in self.engines:
            if engine.get_name().lower() == engine_name.lower():
                return engine.search(query)
        
        # Fallback to first available engine
        if self.engines:
            return self.engines[0].search(query)
        
        logger.warning("No search engines available")
        return []
