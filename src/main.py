"""
Main Orchestrator - Entry point for the Dark Web Crawler.
"""
import json
import logging
import time
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any

from . import config
from .input_manager import InputManager
from .rate_limit_manager import RateLimitManager
from .link_checker import LinkChecker, LinkStatus
from .crawler import TorCrawler
from .parser import ContentParser
from .keyword_extractor import KeywordExtractor
from .search_engine import SearchOrchestrator
from .query_builder import QueryBuilder
from .url_cache import URLCache

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


class DarkWebCrawler:
    """
    Main orchestrator that coordinates:
    1. Search-based URL discovery (NEW)
    2. Input file management
    3. Rate limit tracking
    4. Link checking
    5. Crawling
    6. Parsing and keyword extraction
    7. Output generation
    """
    
    def __init__(self, input_file: str = None, output_dir: str = None):
        self.input_file = input_file or config.INPUT_FILE
        self.output_dir = Path(output_dir or config.OUTPUT_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize core components
        self.input_manager = InputManager(self.input_file)
        self.rate_limit_manager = RateLimitManager(self.input_manager)
        self.link_checker = LinkChecker()
        self.crawler = TorCrawler(self.rate_limit_manager)
        self.parser = ContentParser()
        self.keyword_extractor = KeywordExtractor()
        
        # Initialize discovery components (NEW)
        self.search_orchestrator = SearchOrchestrator(self.crawler)
        self.query_builder = QueryBuilder()
        self.url_cache = URLCache(config.DEDUP_CACHE_FILE)
        
        self.results: List[Dict[str, Any]] = []
    
    def _wait_for_tor(self, max_wait: int = 60) -> bool:
        """Wait for Tor to be ready."""
        logger.info("Waiting for Tor to be ready...")
        
        import requests
        test_url = "http://check.torproject.org"
        
        for i in range(max_wait // 5):
            try:
                response = requests.get(
                    test_url,
                    proxies={
                        'http': config.TOR_PROXY_URL,
                        'https': config.TOR_PROXY_URL,
                    },
                    timeout=10
                )
                if response.status_code == 200:
                    logger.info("Tor is ready!")
                    return True
            except:
                pass
            
            logger.info(f"Waiting for Tor... ({(i+1)*5}s)")
            time.sleep(5)
        
        logger.error("Tor did not become ready in time")
        return False
    
    def process_url(self, url: str) -> Dict[str, Any]:
        """
        Process a single URL through the full pipeline.
        """
        result = {
            'url': url,
            'status': 'pending',
            'crawled_at': datetime.now(timezone.utc).isoformat(),
            'response_time_ms': 0,
        }
        
        try:
            # Step 1: Link check
            logger.info(f"Checking link: {url}")
            check_result = self.link_checker.check(url)
            
            if check_result.status == LinkStatus.RATE_LIMITED:
                logger.warning(f"Rate limited during link check: {url}")
                self.rate_limit_manager.on_rate_limited(url)
                result['status'] = 'rate_limited'
                result['error'] = 'Rate limited during link check'
                return result
            
            if check_result.status not in (LinkStatus.AVAILABLE,):
                logger.warning(f"Link unavailable: {url} - {check_result.status.value}")
                result['status'] = check_result.status.value
                result['error'] = check_result.error
                return result
            
            # Step 2: Crawl
            logger.info(f"Crawling: {url}")
            crawl_result = self.crawler.crawl(url)
            result['response_time_ms'] = crawl_result.response_time_ms
            
            if crawl_result.rate_limited:
                result['status'] = 'rate_limited'
                result['error'] = crawl_result.error
                return result
            
            if not crawl_result.success:
                result['status'] = 'error'
                result['error'] = crawl_result.error
                result['status_code'] = crawl_result.status_code
                return result
            
            # Step 3: Parse content
            logger.info(f"Parsing content: {url}")
            parsed = self.parser.parse(
                crawl_result.html,
                url,
                crawl_result.headers
            )
            
            result['status'] = 'success'
            result['content'] = {
                'title': parsed.title,
                'text': parsed.text[:10000],  # Limit text length
                'text_length': parsed.text_length,
            }
            
            # Step 4: Extract keywords
            logger.info(f"Extracting keywords: {url}")
            result['keywords'] = self.keyword_extractor.extract_as_dict(
                parsed.text,
                config.TOP_KEYWORDS_COUNT
            )
            
            # Step 5: Add links
            result['links'] = {
                'internal': parsed.internal_links[:50],  # Limit count
                'external_onion': parsed.external_onion_links[:50],
                'clearnet': parsed.clearnet_links[:50],
            }
            
            # Step 6: Add files with download links
            result['files'] = {
                'count': len(parsed.files),
                'items': [
                    {
                        'type': f.type,
                        'filename': f.filename,
                        'download_link': f.download_link,
                    }
                    for f in parsed.files[:100]  # Limit count
                ]
            }
            
            # Step 7: Add metadata
            result['metadata'] = {
                'description': parsed.description,
                'headers': dict(list(parsed.headers.items())[:20]),  # Limit headers
            }
            
            logger.info(f"Successfully processed: {url}")
            return result
            
        except Exception as e:
            logger.error(f"Error processing {url}: {e}")
            result['status'] = 'error'
            result['error'] = str(e)[:200]
            return result
    
    def discover_mode(self) -> List[str]:
        """
        Run search-based discovery to find new URLs.
        Parses input file for @search: and @target: directives.
        
        Returns:
            List of newly discovered URLs (not seen before)
        """
        logger.info("=" * 60)
        logger.info("Running Discovery Mode")
        logger.info("=" * 60)
        
        search_queries = []
        target_queries = []
        
        # Parse input file for search directives
        try:
            with open(self.input_file, 'r', encoding='utf-8') as f:
                for line in f:
                    parsed = self.query_builder.parse_input_line(line)
                    if parsed['type'] == 'search':
                        search_queries.append(parsed['value'])
                    elif parsed['type'] == 'target':
                        # Expand target into multiple queries
                        target_queries.extend(
                            self.query_builder.build_targeted_query(parsed['value'])
                        )
        except Exception as e:
            logger.error(f"Error reading input file: {e}")
        
        # Combine all queries
        all_queries = search_queries + target_queries
        
        if not all_queries:
            # No search directives found, use default keyword combinations
            logger.info("No search directives found, using default keyword queries")
            all_queries = self.query_builder.build_queries()[:5]  # Limit default queries
        
        logger.info(f"Executing {len(all_queries)} search queries")
        
        # Run discovery
        all_discovered = self.search_orchestrator.discover_urls(all_queries)
        
        # Filter to only new URLs
        new_urls = []
        for url in all_discovered:
            if self.url_cache.is_new(url):
                self.url_cache.add(url)
                new_urls.append(url)
                logger.info(f"Discovered new URL: {url}")
            else:
                logger.debug(f"Skipping duplicate: {url}")
        
        # Save cache
        self.url_cache.save()
        
        logger.info(f"Discovery complete: {len(new_urls)} new URLs found")
        return new_urls
    
    def run(self) -> None:
        """
        Run the crawler on all links in the input file.
        If discovery mode is enabled, first discovers URLs via search engines.
        """
        logger.info("=" * 60)
        logger.info("Dark Web Crawler Starting")
        logger.info("=" * 60)
        
        # Wait for Tor
        if not self._wait_for_tor():
            logger.error("Exiting: Tor not available")
            return
        
        # Get static links from input file
        links = self.input_manager.get_links()
        
        # Step 0: Discovery mode (if enabled)
        if config.ENABLE_DISCOVERY_MODE:
            discovered_urls = self.discover_mode()
            links.extend(discovered_urls)
            logger.info(f"Added {len(discovered_urls)} discovered URLs to queue")
        
        if not links:
            logger.warning("No links found in input file and no URLs discovered")
            return
        
        logger.info(f"Total {len(links)} links to process")
        
        # Process each link
        for i, url in enumerate(links, 1):
            logger.info(f"[{i}/{len(links)}] Processing: {url}")
            
            result = self.process_url(url)
            self.results.append(result)
            
            # Delay between requests
            if i < len(links):
                logger.debug(f"Waiting {config.DELAY_BETWEEN_REQUESTS}s before next request")
                time.sleep(config.DELAY_BETWEEN_REQUESTS)
        
        # Save results
        self.save_results()
        
        logger.info("=" * 60)
        logger.info("Crawling Complete")
        logger.info(f"Processed: {len(self.results)} URLs")
        logger.info(f"Successful: {sum(1 for r in self.results if r['status'] == 'success')}")
        logger.info("=" * 60)
    
    def save_results(self) -> None:
        """Save results to JSON file."""
        output_file = self.output_dir / 'results.json'
        
        output_data = {
            'crawl_metadata': {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'total_urls': len(self.results),
                'successful': sum(1 for r in self.results if r['status'] == 'success'),
                'failed': sum(1 for r in self.results if r['status'] != 'success'),
            },
            'results': self.results
        }
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"Results saved to: {output_file}")
    
    def cleanup(self) -> None:
        """Clean up resources."""
        self.link_checker.close()
        self.crawler.close()
        self.rate_limit_manager.close()


def main():
    """Main entry point."""
    crawler = DarkWebCrawler()
    
    try:
        crawler.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        raise
    finally:
        crawler.cleanup()


if __name__ == '__main__':
    main()
