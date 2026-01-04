"""
Keyword Extractor - NLP-based keyword extraction using RAKE algorithm.
"""
import logging
import re
from typing import List, Dict
from dataclasses import dataclass

from rake_nltk import Rake

logger = logging.getLogger(__name__)


@dataclass
class KeywordResult:
    """Result of keyword extraction."""
    keyword: str
    score: float


class KeywordExtractor:
    """
    Extracts keywords from text using RAKE (Rapid Automatic Keyword Extraction).
    
    RAKE is fast and doesn't require ML models, making it suitable for
    on-the-fly extraction during crawling.
    """
    
    def __init__(self, min_length: int = 3, max_words: int = 4):
        """
        Initialize keyword extractor.
        
        Args:
            min_length: Minimum character length for keywords
            max_words: Maximum words in a keyword phrase
        """
        self.min_length = min_length
        self.max_words = max_words
        
        # Initialize RAKE
        try:
            self.rake = Rake(
                min_length=1,
                max_length=max_words,
                include_repeated_phrases=False
            )
        except Exception as e:
            logger.warning(f"RAKE initialization warning: {e}")
            self.rake = Rake()
    
    def _clean_text(self, text: str) -> str:
        """Clean text for keyword extraction."""
        # Remove URLs
        text = re.sub(r'https?://\S+', '', text)
        
        # Remove email addresses
        text = re.sub(r'\S+@\S+', '', text)
        
        # Remove special characters but keep spaces
        text = re.sub(r'[^\w\s]', ' ', text)
        
        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        
        return text
    
    def _filter_keyword(self, keyword: str) -> bool:
        """Check if keyword should be included."""
        # Check minimum length
        if len(keyword) < self.min_length:
            return False
        
        # Skip if all numbers
        if keyword.replace(' ', '').isdigit():
            return False
        
        # Skip very short single words
        words = keyword.split()
        if len(words) == 1 and len(keyword) < 4:
            return False
        
        return True
    
    def extract(self, text: str, top_n: int = 20) -> List[KeywordResult]:
        """
        Extract top keywords from text.
        
        Args:
            text: Input text to analyze
            top_n: Number of top keywords to return
            
        Returns:
            List of KeywordResult with keywords and scores
        """
        if not text or len(text.strip()) < 50:
            return []
        
        try:
            # Clean text
            cleaned = self._clean_text(text)
            
            if len(cleaned) < 50:
                return []
            
            # Extract keywords using RAKE
            self.rake.extract_keywords_from_text(cleaned)
            
            # Get ranked phrases with scores
            ranked = self.rake.get_ranked_phrases_with_scores()
            
            # Filter and format results
            results = []
            for score, keyword in ranked:
                keyword = keyword.lower().strip()
                
                if not self._filter_keyword(keyword):
                    continue
                
                # Normalize score to 0-1 range (RAKE scores can be high)
                normalized_score = min(score / 10.0, 1.0)
                
                results.append(KeywordResult(
                    keyword=keyword,
                    score=round(normalized_score, 3)
                ))
                
                if len(results) >= top_n:
                    break
            
            return results
            
        except Exception as e:
            logger.error(f"Keyword extraction error: {e}")
            return []
    
    def extract_as_dict(self, text: str, top_n: int = 20) -> Dict:
        """
        Extract keywords and return as dictionary format for JSON output.
        """
        keywords = self.extract(text, top_n)
        
        return {
            'top_keywords': [
                {'keyword': k.keyword, 'score': k.score}
                for k in keywords
            ],
            'extraction_method': 'rake'
        }
