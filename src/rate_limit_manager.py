"""
Rate Limit Manager - Adaptive rate limit tracking with proactive circuit rotation.
"""
import logging
from typing import Dict, Optional
from urllib.parse import urlparse

from stem import Signal
from stem.control import Controller

from . import config
from .input_manager import InputManager

logger = logging.getLogger(__name__)


class RateLimitManager:
    """
    Manages rate limit tracking and proactive Tor circuit rotation.
    
    - Tracks query count per domain on current circuit
    - Learns rate limit thresholds when rate limited
    - Proactively rotates circuit before hitting threshold
    """
    
    def __init__(self, input_manager: InputManager):
        self.input_manager = input_manager
        self.query_counts: Dict[str, int] = {}  # domain -> count on current circuit
        self.rotation_buffer = config.ROTATION_BUFFER
        self._controller: Optional[Controller] = None
    
    def _get_controller(self) -> Controller:
        """Get or create Tor controller connection."""
        if self._controller is None or not self._controller.is_alive():
            try:
                self._controller = Controller.from_port(
                    address=config.TOR_PROXY_HOST,
                    port=config.TOR_CONTROL_PORT
                )
                self._controller.authenticate(password=config.TOR_CONTROL_PASSWORD)
                logger.info("Connected to Tor control port")
            except Exception as e:
                logger.error(f"Failed to connect to Tor control port: {e}")
                raise
        return self._controller
    
    def _get_domain(self, url: str) -> str:
        """Extract domain from URL."""
        parsed = urlparse(url)
        return parsed.netloc or url
    
    def increment_query_count(self, url: str) -> int:
        """Increment and return query count for domain."""
        domain = self._get_domain(url)
        self.query_counts[domain] = self.query_counts.get(domain, 0) + 1
        return self.query_counts[domain]
    
    def get_query_count(self, url: str) -> int:
        """Get current query count for domain."""
        domain = self._get_domain(url)
        return self.query_counts.get(domain, 0)
    
    def get_threshold(self, url: str) -> int:
        """Get learned threshold for URL."""
        return self.input_manager.get_threshold(url)
    
    def should_rotate_circuit(self, url: str) -> bool:
        """
        Check if circuit should be rotated before this request.
        Returns True if we're approaching the rate limit threshold.
        """
        threshold = self.get_threshold(url)
        if threshold <= 0:
            # Unknown threshold, don't pre-rotate
            return False
        
        current_count = self.get_query_count(url)
        rotate_at = threshold - self.rotation_buffer
        
        if current_count >= rotate_at:
            logger.info(
                f"Proactive rotation: {current_count} queries, "
                f"threshold={threshold}, rotating at {rotate_at}"
            )
            return True
        
        return False
    
    def rotate_circuit(self) -> bool:
        """
        Request a new Tor circuit.
        Returns True if successful.
        """
        try:
            controller = self._get_controller()
            controller.signal(Signal.NEWNYM)
            
            # Reset all query counts for new circuit
            self.query_counts.clear()
            
            logger.info("Tor circuit rotated successfully")
            return True
        except Exception as e:
            logger.error(f"Failed to rotate Tor circuit: {e}")
            return False
    
    def on_rate_limited(self, url: str) -> None:
        """
        Called when a rate limit is detected.
        Learns the threshold and rotates circuit.
        """
        domain = self._get_domain(url)
        current_count = self.query_counts.get(domain, 1)
        
        # Learn the threshold
        old_threshold = self.get_threshold(url)
        
        # Use the lower value if we already have a threshold
        if old_threshold > 0:
            new_threshold = min(old_threshold, current_count)
        else:
            new_threshold = current_count
        
        logger.warning(
            f"Rate limited on {domain} after {current_count} queries. "
            f"Setting threshold to {new_threshold}"
        )
        
        # Save threshold
        self.input_manager.set_threshold(url, new_threshold)
        
        # Rotate circuit
        self.rotate_circuit()
    
    def pre_request_check(self, url: str) -> None:
        """
        Call before each request.
        Rotates circuit if approaching threshold.
        """
        if self.should_rotate_circuit(url):
            self.rotate_circuit()
    
    def post_request(self, url: str) -> None:
        """Call after each successful request."""
        self.increment_query_count(url)
    
    def close(self) -> None:
        """Close controller connection."""
        if self._controller:
            try:
                self._controller.close()
            except:
                pass
            self._controller = None
