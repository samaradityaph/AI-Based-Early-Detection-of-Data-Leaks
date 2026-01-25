"""
Main Orchestrator - Entry point for the Dark Web Crawler.
Supports automatic link discovery and recursive crawling.
"""
import json
import logging
import time
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
from dataclasses import dataclass
from urllib.parse import urlparse

from . import config
from .input_manager import InputManager
from .rate_limit_manager import RateLimitManager
from .link_checker import LinkChecker, LinkStatus
from .crawler import TorCrawler
from .parser import ContentParser
from .keyword_extractor import KeywordExtractor
from .visited_tracker import VisitedTracker
from .link_filter import LinkFilter, LinkInfo

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


@dataclass
class CrawlTask:
    """Represents a URL to crawl with its metadata."""
    url: str
    depth: int = 0
    source_url: Optional[str] = None  # URL that discovered this link


class DarkWebCrawler:
    """
    Main orchestrator that coordinates:
    1. Input file management
    2. Rate limit tracking
    3. Link checking
    4. Crawling
    5. Parsing and keyword extraction
    6. Output generation
    7. Automatic link following (NEW)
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
        
        # Initialize auto-crawl components
        self.visited_tracker = VisitedTracker(config.VISITED_URL_TTL)
        self.link_filter = LinkFilter()
        
        # Crawl queue for BFS traversal
        self.crawl_queue: deque[CrawlTask] = deque()
        
        self.results: List[Dict[str, Any]] = []
        self.total_crawled = 0
    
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
    
    def _get_domain(self, url: str) -> str:
        """Extract domain from URL."""
        try:
            return urlparse(url).netloc.lower()
        except:
            return url
    
    def _should_follow_link(self, url: str, current_depth: int) -> Tuple[bool, str]:
        """
        Determine if a discovered link should be followed.
        
        Returns:
            Tuple of (should_follow, reason_if_not)
        """
        # Check if auto-follow is enabled
        if not config.AUTO_FOLLOW_LINKS:
            return False, "Auto-follow disabled"
        
        # Check depth limit
        if current_depth >= config.MAX_CRAWL_DEPTH:
            return False, f"Depth limit reached ({current_depth} >= {config.MAX_CRAWL_DEPTH})"
        
        # Check total URL limit
        if self.total_crawled >= config.MAX_TOTAL_URLS:
            return False, f"Total URL limit reached ({self.total_crawled} >= {config.MAX_TOTAL_URLS})"
        
        # Check if already visited
        if self.visited_tracker.is_visited(url):
            return False, "Already visited"
        
        # Check domain limit
        domain_count = self.visited_tracker.get_domain_count(url)
        if domain_count >= config.MAX_URLS_PER_DOMAIN:
            return False, f"Domain limit reached ({domain_count} >= {config.MAX_URLS_PER_DOMAIN})"
        
        # Check link filter (bot trap detection)
        if not self.link_filter.is_safe_link(url):
            return False, "Blocked by link filter"
        
        return True, ""
    
    def _categorize_for_follow(self, url: str, base_url: str) -> Optional[str]:
        """
        Categorize a URL for following decision.
        
        Returns:
            'internal', 'external_onion', 'clearnet', or None if shouldn't follow
        """
        try:
            base_domain = self._get_domain(base_url)
            link_domain = self._get_domain(url)
            parsed = urlparse(url)
            
            # Internal link (same domain)
            if link_domain == base_domain:
                return 'internal'
            
            # External .onion
            if '.onion' in link_domain:
                if config.FOLLOW_EXTERNAL_ONION:
                    return 'external_onion'
                return None
            
            # Clearnet
            if parsed.scheme in ('http', 'https'):
                if config.FOLLOW_CLEARNET:
                    return 'clearnet'
                return None
            
        except Exception:
            pass
        
        return None
    
    def _extract_followable_links(
        self, 
        parsed_result: Any, 
        base_url: str,
        current_depth: int
    ) -> List[CrawlTask]:
        """
        Extract links from parsed content that should be followed.
        
        Returns:
            List of CrawlTask objects for links to crawl
        """
        tasks = []
        all_links = []
        
        # Collect all links
        all_links.extend(parsed_result.internal_links)
        
        if config.FOLLOW_EXTERNAL_ONION:
            all_links.extend(parsed_result.external_onion_links)
        
        if config.FOLLOW_CLEARNET:
            all_links.extend(parsed_result.clearnet_links)
        
        for link_url in all_links:
            should_follow, reason = self._should_follow_link(link_url, current_depth)
            
            if should_follow:
                # Check category
                category = self._categorize_for_follow(link_url, base_url)
                if category:
                    tasks.append(CrawlTask(
                        url=link_url,
                        depth=current_depth + 1,
                        source_url=base_url
                    ))
                    logger.debug(f"Queue link ({category}, depth {current_depth + 1}): {link_url}")
            else:
                logger.debug(f"Skip link: {link_url} - {reason}")
        
        return tasks
    
    def process_url(self, task: CrawlTask) -> Dict[str, Any]:
        """
        Process a single URL through the full pipeline.
        """
        url = task.url
        result = {
            'url': url,
            'status': 'pending',
            'crawled_at': datetime.now(timezone.utc).isoformat(),
            'response_time_ms': 0,
            'depth': task.depth,
            'source_url': task.source_url,
        }
        
        try:
            # Mark as visited
            self.visited_tracker.add(url)
            self.total_crawled += 1
            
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
            
            # Step 8: Queue discovered links for auto-crawling
            if config.AUTO_FOLLOW_LINKS:
                new_tasks = self._extract_followable_links(parsed, url, task.depth)
                for new_task in new_tasks:
                    if not self.visited_tracker.is_visited(new_task.url):
                        self.crawl_queue.append(new_task)
                
                result['discovered_links'] = len(new_tasks)
                logger.info(f"Discovered {len(new_tasks)} new links to crawl from: {url}")
            
            logger.info(f"Successfully processed: {url}")
            return result
            
        except Exception as e:
            logger.error(f"Error processing {url}: {e}")
            result['status'] = 'error'
            result['error'] = str(e)[:200]
            return result
    
    def run(self) -> None:
        """
        Run the crawler on all links in the input file,
        automatically following discovered links.
        """
        logger.info("=" * 60)
        logger.info("Dark Web Crawler Starting")
        logger.info(f"Auto-follow: {config.AUTO_FOLLOW_LINKS}")
        logger.info(f"Max depth: {config.MAX_CRAWL_DEPTH}")
        logger.info(f"Max URLs per domain: {config.MAX_URLS_PER_DOMAIN}")
        logger.info(f"Max total URLs: {config.MAX_TOTAL_URLS}")
        logger.info("=" * 60)
        
        # Wait for Tor
        if not self._wait_for_tor():
            logger.error("Exiting: Tor not available")
            return
        
        # Get seed links
        seed_links = self.input_manager.get_links()
        
        if not seed_links:
            logger.warning("No links found in input file")
            return
        
        logger.info(f"Found {len(seed_links)} seed links to process")
        
        # Initialize queue with seed links
        for url in seed_links:
            self.crawl_queue.append(CrawlTask(
                url=url,
                depth=0,
                source_url=None
            ))
            self.visited_tracker.add(url)  # Mark seeds as "queued"
        
        # Process queue (BFS)
        processed_count = 0
        while self.crawl_queue:
            # Check total limit
            if self.total_crawled >= config.MAX_TOTAL_URLS:
                logger.info(f"Stopping: Total URL limit reached ({config.MAX_TOTAL_URLS})")
                break
            
            task = self.crawl_queue.popleft()
            processed_count += 1
            
            # Log progress
            queue_size = len(self.crawl_queue)
            logger.info(
                f"[{processed_count}] Processing (depth {task.depth}, "
                f"queue: {queue_size}): {task.url}"
            )
            
            result = self.process_url(task)
            self.results.append(result)
            
            # Delay between requests
            if self.crawl_queue:
                logger.debug(f"Waiting {config.DELAY_BETWEEN_REQUESTS}s before next request")
                time.sleep(config.DELAY_BETWEEN_REQUESTS)
        
        # Save results
        self.save_results()
        
        # Print summary
        logger.info("=" * 60)
        logger.info("Crawling Complete")
        logger.info(f"Seed URLs: {len(seed_links)}")
        logger.info(f"Total processed: {len(self.results)}")
        logger.info(f"Successful: {sum(1 for r in self.results if r['status'] == 'success')}")
        logger.info(f"Failed: {sum(1 for r in self.results if r['status'] != 'success')}")
        
        # Depth breakdown
        depth_counts = {}
        for r in self.results:
            d = r.get('depth', 0)
            depth_counts[d] = depth_counts.get(d, 0) + 1
        logger.info(f"By depth: {depth_counts}")
        
        # Visited tracker stats
        stats = self.visited_tracker.get_stats()
        logger.info(f"Domains crawled: {stats['domains']}")
        logger.info("=" * 60)
    
    def save_results(self) -> None:
        """Save results to JSON file."""
        output_file = self.output_dir / 'results.json'
        
        # Calculate stats
        depth_counts = {}
        for r in self.results:
            d = r.get('depth', 0)
            depth_counts[d] = depth_counts.get(d, 0) + 1
        
        output_data = {
            'crawl_metadata': {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'total_urls': len(self.results),
                'successful': sum(1 for r in self.results if r['status'] == 'success'),
                'failed': sum(1 for r in self.results if r['status'] != 'success'),
                'auto_follow_enabled': config.AUTO_FOLLOW_LINKS,
                'max_depth': config.MAX_CRAWL_DEPTH,
                'depth_breakdown': depth_counts,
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
        self.visited_tracker.clear()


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
