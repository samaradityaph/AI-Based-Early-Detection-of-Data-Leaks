"""
Query Builder - Generate search queries from keyword configuration.
"""
import logging
from typing import List
from urllib.parse import quote_plus

from . import config

logger = logging.getLogger(__name__)


class QueryBuilder:
    """
    Builds search queries from keyword categories.
    Combines different keyword types to create effective search queries.
    """
    
    def __init__(self):
        self.keywords = config.LEAK_KEYWORDS
    
    def build_queries(self) -> List[str]:
        """
        Generate search queries by combining keyword categories.
        Creates combinations like "breach database", "leak credentials", etc.
        """
        queries = []
        
        breach_terms = self.keywords.get('breach_terms', [])
        data_types = self.keywords.get('data_types', [])
        
        # Combine breach terms with data types
        for breach in breach_terms:
            for data_type in data_types:
                query = f"{breach} {data_type}"
                queries.append(query)
        
        # Add single breach terms as well
        queries.extend(breach_terms)
        
        logger.info(f"Generated {len(queries)} search queries")
        return queries
    
    def build_targeted_query(self, target: str) -> List[str]:
        """
        Build queries for a specific company/domain.
        
        Args:
            target: Company name or domain to search for
        
        Returns:
            List of queries like "companyname breach", "companyname leak"
        """
        queries = []
        breach_terms = self.keywords.get('breach_terms', [])
        
        for term in breach_terms:
            queries.append(f"{target} {term}")
        
        return queries
    
    def encode_query(self, query: str) -> str:
        """URL-encode a query string."""
        return quote_plus(query)
    
    def parse_input_line(self, line: str) -> dict:
        """
        Parse a line from links.txt to determine its type.
        
        Returns:
            dict with 'type' ('url', 'search', 'target') and 'value'
        """
        line = line.strip()
        
        if not line or line.startswith('#'):
            return {'type': 'comment', 'value': ''}
        
        if line.startswith('@search:'):
            query = line[8:].strip()
            return {'type': 'search', 'value': query}
        
        if line.startswith('@target:'):
            target = line[8:].strip()
            return {'type': 'target', 'value': target}
        
        if line.startswith('http'):
            return {'type': 'url', 'value': line}
        
        return {'type': 'unknown', 'value': line}
