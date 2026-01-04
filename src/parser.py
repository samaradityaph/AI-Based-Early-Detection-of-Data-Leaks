"""
Content Parser - Extract text, links, and files from HTML content.
"""
import re
import logging
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

from . import config

logger = logging.getLogger(__name__)


@dataclass
class FileInfo:
    """Information about a detected file."""
    type: str
    filename: str
    url: str
    download_link: str


@dataclass
class ParsedContent:
    """Parsed content from a web page."""
    title: str = ""
    text: str = ""
    text_length: int = 0
    description: str = ""
    
    internal_links: List[str] = field(default_factory=list)
    external_onion_links: List[str] = field(default_factory=list)
    clearnet_links: List[str] = field(default_factory=list)
    
    files: List[FileInfo] = field(default_factory=list)
    headers: Dict[str, str] = field(default_factory=dict)


class ContentParser:
    """
    Parses HTML content to extract:
    - Plain text
    - Page title and description
    - All links (categorized)
    - File references with download URLs
    """
    
    def __init__(self):
        # Compile regex for file detection
        ext_pattern = '|'.join(config.ALL_FILE_EXTENSIONS)
        self.file_pattern = re.compile(
            rf'href=["\']([^"\']*\.({ext_pattern}))["\']',
            re.IGNORECASE
        )
    
    def _get_file_type(self, filename: str) -> str:
        """Determine file type from extension."""
        ext = filename.rsplit('.', 1)[-1].lower()
        for file_type, extensions in config.FILE_EXTENSIONS.items():
            if ext in extensions:
                return file_type
        return 'other'
    
    def _is_onion_url(self, url: str) -> bool:
        """Check if URL is an .onion address."""
        return '.onion' in url.lower()
    
    def _categorize_link(self, link: str, base_url: str) -> Optional[str]:
        """
        Categorize a link as internal, external_onion, or clearnet.
        Returns None if invalid.
        """
        if not link or link.startswith(('#', 'javascript:', 'mailto:')):
            return None
        
        # Make absolute URL
        absolute_url = urljoin(base_url, link)
        
        # Parse URLs
        base_parsed = urlparse(base_url)
        link_parsed = urlparse(absolute_url)
        
        # Check if same domain (internal)
        if link_parsed.netloc == base_parsed.netloc:
            return 'internal'
        
        # Check if onion
        if self._is_onion_url(absolute_url):
            return 'external_onion'
        
        # Clearnet
        if link_parsed.scheme in ('http', 'https'):
            return 'clearnet'
        
        return None
    
    def parse(self, html: str, base_url: str, response_headers: Dict[str, str] = None) -> ParsedContent:
        """
        Parse HTML content and extract all information.
        """
        result = ParsedContent()
        result.headers = response_headers or {}
        
        try:
            soup = BeautifulSoup(html, 'lxml')
        except Exception:
            # Fallback to html.parser if lxml fails
            soup = BeautifulSoup(html, 'html.parser')
        
        # Extract title
        title_tag = soup.find('title')
        if title_tag:
            result.title = title_tag.get_text(strip=True)
        
        # Extract meta description
        meta_desc = soup.find('meta', attrs={'name': 'description'})
        if meta_desc and meta_desc.get('content'):
            result.description = meta_desc['content']
        
        # Remove script and style elements for text extraction
        for element in soup(['script', 'style', 'nav', 'footer', 'header']):
            element.decompose()
        
        # Extract plain text
        result.text = soup.get_text(separator=' ', strip=True)
        # Clean up whitespace
        result.text = re.sub(r'\s+', ' ', result.text).strip()
        result.text_length = len(result.text)
        
        # Extract all links
        seen_links = set()
        for a_tag in soup.find_all('a', href=True):
            href = a_tag['href']
            absolute_url = urljoin(base_url, href)
            
            if absolute_url in seen_links:
                continue
            seen_links.add(absolute_url)
            
            category = self._categorize_link(href, base_url)
            if category == 'internal':
                result.internal_links.append(absolute_url)
            elif category == 'external_onion':
                result.external_onion_links.append(absolute_url)
            elif category == 'clearnet':
                result.clearnet_links.append(absolute_url)
        
        # Detect files
        seen_files = set()
        
        # Check href attributes
        for a_tag in soup.find_all('a', href=True):
            href = a_tag['href']
            self._check_for_file(href, base_url, result, seen_files)
        
        # Check src attributes (for images, etc.)
        for tag in soup.find_all(src=True):
            src = tag['src']
            self._check_for_file(src, base_url, result, seen_files)
        
        # Also search raw HTML for file patterns
        for match in self.file_pattern.finditer(html):
            file_url = match.group(1)
            self._check_for_file(file_url, base_url, result, seen_files)
        
        return result
    
    def _check_for_file(self, url: str, base_url: str, result: ParsedContent, seen: set) -> None:
        """Check if URL points to a file and add to results."""
        if not url:
            return
        
        absolute_url = urljoin(base_url, url)
        
        if absolute_url in seen:
            return
        
        # Check extension
        path = urlparse(absolute_url).path.lower()
        for ext in config.ALL_FILE_EXTENSIONS:
            if path.endswith(f'.{ext}'):
                seen.add(absolute_url)
                
                # Extract filename
                filename = path.rsplit('/', 1)[-1]
                if not filename:
                    filename = f"file.{ext}"
                
                file_info = FileInfo(
                    type=self._get_file_type(filename),
                    filename=filename,
                    url=absolute_url,
                    download_link=absolute_url
                )
                result.files.append(file_info)
                break
