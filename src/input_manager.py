"""
Input Manager - Handles reading/writing the links file with rate limit data.
"""
import re
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass, field


@dataclass
class LinkEntry:
    """Represents a link entry with its rate limit data."""
    url: str
    queries_before_ratelimit: int = 0  # 0 = unknown threshold
    
    def to_string(self) -> str:
        """Convert to file format string."""
        lines = [self.url]
        if self.queries_before_ratelimit > 0:
            lines.append(f"  queries_before_ratelimit: {self.queries_before_ratelimit}")
        return '\n'.join(lines)


class InputManager:
    """Manages the input links file with rate limit tracking."""
    
    def __init__(self, file_path: str):
        self.file_path = Path(file_path)
        self.entries: Dict[str, LinkEntry] = {}
        self._load()
    
    def _load(self) -> None:
        """Load links and metadata from file."""
        if not self.file_path.exists():
            return
        
        content = self.file_path.read_text(encoding='utf-8')
        lines = content.split('\n')
        
        current_url: Optional[str] = None
        current_entry: Optional[LinkEntry] = None
        
        for line in lines:
            stripped = line.strip()
            
            # Skip empty lines and comments
            if not stripped or stripped.startswith('#'):
                continue
            
            # Check if it's a URL (starts with http)
            if stripped.startswith('http'):
                # Save previous entry
                if current_entry:
                    self.entries[current_entry.url] = current_entry
                
                current_url = stripped
                current_entry = LinkEntry(url=current_url)
            
            # Check if it's metadata (indented)
            elif line.startswith('  ') and current_entry:
                # Parse key: value
                match = re.match(r'\s*(\w+):\s*(\d+)', stripped)
                if match:
                    key, value = match.groups()
                    if key == 'queries_before_ratelimit':
                        current_entry.queries_before_ratelimit = int(value)
        
        # Save last entry
        if current_entry:
            self.entries[current_entry.url] = current_entry
    
    def save(self) -> None:
        """Save all entries back to file."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        
        lines = [
            "# Dark Web Crawler - Links File",
            "# Rate limit thresholds are learned automatically",
            ""
        ]
        
        for entry in self.entries.values():
            lines.append(entry.to_string())
            lines.append("")  # Blank line between entries
        
        self.file_path.write_text('\n'.join(lines), encoding='utf-8')
    
    def get_links(self) -> List[str]:
        """Get all URLs."""
        return list(self.entries.keys())
    
    def get_threshold(self, url: str) -> int:
        """Get rate limit threshold for a URL."""
        entry = self.entries.get(url)
        return entry.queries_before_ratelimit if entry else 0
    
    def set_threshold(self, url: str, threshold: int) -> None:
        """Set rate limit threshold for a URL."""
        if url in self.entries:
            self.entries[url].queries_before_ratelimit = threshold
        else:
            self.entries[url] = LinkEntry(url=url, queries_before_ratelimit=threshold)
        self.save()
    
    def add_link(self, url: str) -> None:
        """Add a new link if not exists."""
        if url not in self.entries:
            self.entries[url] = LinkEntry(url=url)
            self.save()
    
    def get_domain(self, url: str) -> str:
        """Extract domain from URL."""
        match = re.match(r'https?://([^/]+)', url)
        return match.group(1) if match else url
