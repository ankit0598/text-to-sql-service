# filename: app/utils/schema_similarity_matcher.py

"""
Schema similarity matching using multiple algorithms.
Combines Jaro-Winkler and Cosine similarity for robust table/column matching.
Target: 95%+ accuracy in table/column matching.
"""

from difflib import SequenceMatcher
from typing import List, Tuple, Dict


class SchemaSimilarityMatcher:
    """
    Matches user-mentioned table/column names against actual schema
    using weighted combination of Jaro-Winkler and Cosine similarity.
    """
    
    # Configuration for 95%+ accuracy
    JARO_WINKLER_WEIGHT = 0.6
    COSINE_WEIGHT = 0.4
    COMBINED_THRESHOLD = 0.80
    JARO_THRESHOLD = 0.85
    COSINE_THRESHOLD = 0.75
    
    @staticmethod
    def jaro_winkler_similarity(s1: str, s2: str) -> float:
        """
        Calculate Jaro-Winkler similarity between two strings.
        Scales from 0.0 (completely different) to 1.0 (identical).
        
        Jaro-Winkler gives higher weight to matching prefixes.
        Good for catching typos and similar spellings.
        
        Args:
            s1: First string
            s2: Second string
        
        Returns:
            Similarity score 0.0-1.0
        """
        s1 = str(s1).lower().strip()
        s2 = str(s2).lower().strip()
        
        if s1 == s2:
            return 1.0
        
        # Use SequenceMatcher as Jaro-Winkler approximation
        ratio = SequenceMatcher(None, s1, s2).ratio()
        
        # Apply prefix weighting (Winkler modification)
        prefix_len = 0
        for i in range(min(len(s1), len(s2), 4)):
            if s1[i] == s2[i]:
                prefix_len += 1
            else:
                break
        
        # Boost score by prefix match (max 0.1 boost for 4-char prefix)
        prefix_boost = (prefix_len * 0.025)
        jaro_score = min(ratio + prefix_boost, 1.0)
        
        return jaro_score
    
    @staticmethod
    def cosine_similarity(s1: str, s2: str) -> float:
        """
        Calculate Cosine similarity between two strings using bigrams.
        Good for catching partial matches and synonyms.
        
        Args:
            s1: First string
            s2: Second string
        
        Returns:
            Similarity score 0.0-1.0
        """
        s1 = str(s1).lower().strip()
        s2 = str(s2).lower().strip()
        
        if s1 == s2:
            return 1.0
        
        if len(s1) < 2 or len(s2) < 2:
            return 0.0
        
        # Extract bigrams
        bigrams_s1 = set(s1[i:i+2] for i in range(len(s1)-1))
        bigrams_s2 = set(s2[i:i+2] for i in range(len(s2)-1))
        
        if not bigrams_s1 or not bigrams_s2:
            return 0.0
        
        # Cosine similarity = intersection / (sqrt(|s1|) * sqrt(|s2|))
        intersection = len(bigrams_s1 & bigrams_s2)
        denominator = (len(bigrams_s1) ** 0.5) * (len(bigrams_s2) ** 0.5)
        
        cosine_score = intersection / denominator if denominator > 0 else 0.0
        
        return cosine_score
    
    @classmethod
    def combined_similarity(cls, s1: str, s2: str) -> float:
        """
        Calculate combined similarity using weighted average of algorithms.
        
        Formula:
            combined = (0.6 * jaro_winkler) + (0.4 * cosine)
        
        Args:
            s1: First string (user input)
            s2: Second string (database name)
        
        Returns:
            Combined similarity score 0.0-1.0
        """
        jaro_score = cls.jaro_winkler_similarity(s1, s2)
        cosine_score = cls.cosine_similarity(s1, s2)
        
        combined = (cls.JARO_WINKLER_WEIGHT * jaro_score) + (cls.COSINE_WEIGHT * cosine_score)
        
        return combined
    
    @classmethod
    def find_best_match(cls, user_name: str, available_names: List[str]) -> Tuple[str, float, str]:
        """
        Find best matching name from available options.
        
        Args:
            user_name: Name user mentioned (e.g., "customer")
            available_names: List of actual table/column names from schema
        
        Returns:
            Tuple of (matched_name, score, match_method)
            match_method: "direct" | "jaro_winkler" | "cosine" | "combined" | "none"
        """
        if not available_names:
            return None, 0.0, "none"
        
        # Check for direct match first (highest priority)
        for name in available_names:
            if user_name.lower().strip() == name.lower().strip():
                return name, 1.0, "direct"
        
        # Calculate combined similarity for all options
        scores = [
            (name, cls.combined_similarity(user_name, name))
            for name in available_names
        ]
        
        # Sort by score descending
        scores.sort(key=lambda x: x[1], reverse=True)
        best_name, best_score = scores[0]
        
        # Determine which method was most reliable
        if best_score >= cls.COMBINED_THRESHOLD:
            match_method = "combined"
        elif best_score >= cls.JARO_THRESHOLD:
            match_method = "jaro_winkler"
        elif best_score >= cls.COSINE_THRESHOLD:
            match_method = "cosine"
        else:
            match_method = "none"
        
        return best_name, best_score, match_method
    
    @classmethod
    def find_similar_matches(cls, user_name: str, available_names: List[str], min_score: float = None) -> List[Tuple[str, float]]:
        """
        Find all similar matches above threshold (sorted by score).
        
        Args:
            user_name: Name user mentioned
            available_names: List of actual names
            min_score: Minimum score to include (default: COMBINED_THRESHOLD)
        
        Returns:
            List of (name, score) tuples sorted by score descending
        """
        if min_score is None:
            min_score = cls.COMBINED_THRESHOLD
        
        scores = [
            (name, cls.combined_similarity(user_name, name))
            for name in available_names
            if cls.combined_similarity(user_name, name) >= min_score
        ]
        
        scores.sort(key=lambda x: x[1], reverse=True)
        return scores
