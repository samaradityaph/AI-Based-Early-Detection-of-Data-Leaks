"""
Link Filter - Smart link filtering to avoid bot traps and anti-scraper mechanisms.
Identifies "legal" links safe for automated crawling.
"""
import logging
import re
from typing import List, Optional, Set, Tuple
from urllib.parse import urlparse, parse_qs
from dataclasses import dataclass

from bs4 import Tag

from . import config

logger = logging.getLogger(__name__)


@dataclass
class LinkInfo:
    """Extended link information for filtering decisions."""
    url: str
    anchor_text: str = ""
    is_hidden: bool = False
    is_nofollow: bool = False
    in_noscript: bool = False
    element: Optional[Tag] = None


class LinkFilter:
    """
    Filters links to identify safe, legal links and avoid bot traps.
    
    Applies multiple heuristics:
    - URL pattern blocklist (logout, trap, honeypot, etc.)
    - Hidden link detection (CSS display:none, off-screen)
    - Query parameter analysis
    - Domain/depth limiting
    """
    
    # Default trap patterns if not in config
    DEFAULT_TRAP_PATTERNS = [
        'logout', 'signout', 'log-out', 'sign-out',
        'delete', 'remove', 'unsubscribe',
        'trap', 'honeypot', 'honey-pot', 
        'spider', 'crawler', 'bot',
        'captcha', 'verify', 'human',
        '/wp-admin', '/admin', '/administrator',
        'javascript:', 'mailto:', 'tel:',
    ]
    
    # Suspicious query parameters
    SUSPICIOUS_PARAMS = [
        'trap', 'bot', 'test', 'debug', 'honeypot',
        'spider', 'crawler', 'verify'
    ]
    
    # File extensions that are typically not HTML pages
    NON_PAGE_EXTENSIONS = [
        'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx',
        'zip', 'rar', '7z', 'tar', 'gz',
        'jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'svg', 'ico',
        'mp3', 'mp4', 'avi', 'mkv', 'wav', 'webm',
        'exe', 'msi', 'dmg', 'apk',
        'css', 'js', 'json', 'xml', 'rss', 'atom'
    ]
    
    def __init__(
        self,
        trap_patterns: Optional[List[str]] = None,
        max_query_params: Optional[int] = None,
        max_url_length: int = 2000,
        allow_file_links: bool = False
    ):
        """
        Initialize the link filter.
        
        Args:
            trap_patterns: URL patterns to block (uses config or defaults)
            max_query_params: Max query parameters allowed (uses config or 5)
            max_url_length: Maximum URL length to accept
            allow_file_links: Whether to allow links to files (PDFs, images, etc.)
        """
        self.trap_patterns = trap_patterns or getattr(
            config, 'TRAP_URL_PATTERNS', self.DEFAULT_TRAP_PATTERNS
        )
        self.max_query_params = max_query_params or getattr(
            config, 'MAX_QUERY_PARAMS', 5
        )
        self.max_url_length = max_url_length
        self.allow_file_links = allow_file_links
        
        # Compile patterns for efficiency
        self._trap_regex = re.compile(
            '|'.join(re.escape(p) for p in self.trap_patterns),
            re.IGNORECASE
        )
        
        # Compile extension pattern
        ext_pattern = '|'.join(re.escape(e) for e in self.NON_PAGE_EXTENSIONS)
        self._file_regex = re.compile(rf'\.({ext_pattern})(\?|#|$)', re.IGNORECASE)
    
    def is_safe_url_pattern(self, url: str) -> Tuple[bool, str]:
        """
        Check if URL pattern is safe (not a trap).
        
        Returns:
            Tuple of (is_safe, reason_if_blocked)
        """
        # Check length
        if len(url) > self.max_url_length:
            return False, f"URL too long ({len(url)} > {self.max_url_length})"
        
        # Check for trap patterns
        if self._trap_regex.search(url):
            match = self._trap_regex.search(url)
            return False, f"Matches trap pattern: {match.group()}"
        
        # Parse URL
        try:
            parsed = urlparse(url)
        except Exception as e:
            return False, f"Invalid URL: {e}"
        
        # Check for file extensions (non-page content)
        if not self.allow_file_links and self._file_regex.search(parsed.path):
            return False, "Links to non-HTML file"
        
        # Check query parameters
        if parsed.query:
            params = parse_qs(parsed.query)
            
            # Too many parameters (possible trap)
            if len(params) > self.max_query_params:
                return False, f"Too many query params ({len(params)} > {self.max_query_params})"
            
            # Suspicious parameter names
            for param in params.keys():
                param_lower = param.lower()
                for suspicious in self.SUSPICIOUS_PARAMS:
                    if suspicious in param_lower:
                        return False, f"Suspicious query param: {param}"
        
        # Check for data: URLs
        if parsed.scheme == 'data':
            return False, "Data URL not allowed"
        
        # Check for empty path with suspicious query
        if not parsed.path or parsed.path == '/':
            if parsed.query and len(parsed.query) > 100:
                return False, "Suspicious: empty path with long query string"
        
        return True, ""
    
    def is_hidden_link(self, link_info: LinkInfo) -> Tuple[bool, str]:
        """
        Check if a link is hidden (potential honeypot).
        
        Returns:
            Tuple of (is_hidden, reason)
        """
        if link_info.is_hidden:
            return True, "Link marked as hidden"
        
        if link_info.in_noscript:
            return True, "Link inside <noscript> tag"
        
        if link_info.element is not None:
            # Check inline styles
            style = link_info.element.get('style', '')
            if style:
                style_lower = style.lower()
                
                # Check for hidden styles
                if 'display:none' in style_lower.replace(' ', ''):
                    return True, "CSS display:none"
                if 'visibility:hidden' in style_lower.replace(' ', ''):
                    return True, "CSS visibility:hidden"
                if 'opacity:0' in style_lower.replace(' ', ''):
                    return True, "CSS opacity:0"
                
                # Check for off-screen positioning
                if re.search(r'left:\s*-\d{3,}', style_lower):
                    return True, "Positioned off-screen (left)"
                if re.search(r'top:\s*-\d{3,}', style_lower):
                    return True, "Positioned off-screen (top)"
                
                # Check for zero dimensions
                if re.search(r'(width|height):\s*0', style_lower):
                    return True, "Zero dimensions"
            
            # Check for hidden class names
            class_attr = link_info.element.get('class', [])
            if isinstance(class_attr, list):
                class_str = ' '.join(class_attr).lower()
            else:
                class_str = str(class_attr).lower()
            
            hidden_classes = ['hidden', 'hide', 'invisible', 'd-none', 'sr-only']
            for hidden_class in hidden_classes:
                if hidden_class in class_str:
                    return True, f"Hidden class: {hidden_class}"
        
        return False, ""
    
    def is_suspicious_anchor(self, link_info: LinkInfo) -> Tuple[bool, str]:
        """
        Check if anchor text is suspicious.
        
        Returns:
            Tuple of (is_suspicious, reason)
        """
        anchor = link_info.anchor_text.strip().lower()
        
        # Empty or whitespace-only anchor
        if not anchor:
            # Empty anchors are common for image links, check if it has children
            if link_info.element is not None:
                # Check if it contains an image or any visible content
                if link_info.element.find(['img', 'svg', 'picture']):
                    return False, ""
            return True, "Empty anchor text"
        
        # Very short suspicious anchors
        if anchor in ['here', 'click', 'link', 'this', '.', ',', '-']:
            return True, f"Suspicious anchor text: '{anchor}'"
        
        # Trap keywords in anchor
        trap_keywords = ['trap', 'honeypot', 'spider', 'test link', 'do not click']
        for keyword in trap_keywords:
            if keyword in anchor:
                return True, f"Trap keyword in anchor: '{keyword}'"
        
        return False, ""
    
    def filter_link(self, link_info: LinkInfo) -> Tuple[bool, str]:
        """
        Apply all filters to a link.
        
        Args:
            link_info: LinkInfo object with URL and metadata
            
        Returns:
            Tuple of (is_allowed, reason_if_blocked)
        """
        # Check URL pattern
        is_safe, reason = self.is_safe_url_pattern(link_info.url)
        if not is_safe:
            logger.debug(f"Blocked (pattern): {link_info.url} - {reason}")
            return False, reason
        
        # Check if hidden
        is_hidden, reason = self.is_hidden_link(link_info)
        if is_hidden:
            logger.debug(f"Blocked (hidden): {link_info.url} - {reason}")
            return False, reason
        
        # Check nofollow (same-domain nofollow is unusual)
        if link_info.is_nofollow:
            logger.debug(f"Blocked (nofollow): {link_info.url}")
            return False, "Has rel=nofollow"
        
        # Check anchor text
        is_suspicious, reason = self.is_suspicious_anchor(link_info)
        if is_suspicious:
            # Don't block, just warn - empty anchors are common
            logger.debug(f"Warning (anchor): {link_info.url} - {reason}")
            # Continue allowing for now
        
        return True, ""
    
    def filter_links(self, links: List[LinkInfo]) -> List[LinkInfo]:
        """
        Filter a list of links, returning only safe ones.
        
        Args:
            links: List of LinkInfo objects
            
        Returns:
            Filtered list of safe LinkInfo objects
        """
        safe_links = []
        blocked_count = 0
        
        for link in links:
            is_allowed, reason = self.filter_link(link)
            if is_allowed:
                safe_links.append(link)
            else:
                blocked_count += 1
        
        if blocked_count > 0:
            logger.info(f"Filtered {blocked_count} of {len(links)} links")
        
        return safe_links
    
    def is_safe_link(self, url: str) -> bool:
        """
        Quick check if a URL is safe (simplified, no element context).
        
        Args:
            url: URL to check
            
        Returns:
            True if URL passes pattern checks
        """
        is_safe, _ = self.is_safe_url_pattern(url)
        return is_safe
