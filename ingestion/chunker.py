# ingestion/chunker.py
import re
from typing import List
import nltk
from nltk.tokenize import sent_tokenize

from api.logger import get_logger
from config import CHUNK_MAX_WORDS, CHUNK_OVERLAP_WORDS, CHUNK_MIN_WORDS

logger = get_logger("ingestion.chunker")


def _ensure_nltk_punkt():
    """Ensure NLTK punkt tokenizer is available."""
    try:
        nltk.data.find("tokenizers/punkt")
        return True
    except LookupError:
        pass
    
    try:
        nltk.data.find("tokenizers/punkt_tab")
        return True
    except LookupError:
        logger.warning("NLTK punkt tokenizer not found - using fallback splitting")
        return False


def _split_into_sentences(text: str) -> List[str]:
    """Split text into sentences using NLTK or fallback."""
    if not text or not text.strip():
        return []
    
    if _ensure_nltk_punkt():
        try:
            return sent_tokenize(text)
        except Exception:
            logger.warning("NLTK sent_tokenize failed, using fallback")
    
    # Fallback: split on period + space/newline
    sentences = re.split(r'(?<=[.!?])\s+', text)
    return [s.strip() for s in sentences if s.strip()]


def _count_words(text: str) -> int:
    """Quick word count."""
    return len(text.split())


def split_document(
    text: str,
    max_words: int = None,
    overlap_words: int = None,
    min_words: int = None,
) -> List[str]:
    """
    Split document into overlapping chunks by sentence boundaries.
    
    Args:
        text: Input text to chunk
        max_words: Maximum words per chunk (default from config)
        overlap_words: Words to overlap between chunks (default from config)
        min_words: Minimum words to keep a chunk (default from config)
    
    Returns:
        List of text chunks
    """
    max_words = max_words or CHUNK_MAX_WORDS
    overlap_words = overlap_words or CHUNK_OVERLAP_WORDS
    min_words = min_words or CHUNK_MIN_WORDS
    
    text = (text or "").strip()
    if not text:
        return []
    
    # If text is already small enough, return as single chunk
    total_words = _count_words(text)
    if total_words <= max_words:
        return [text] if total_words >= min_words else []
    
    sentences = _split_into_sentences(text)
    if not sentences:
        # Fallback: split by max_words directly
        words = text.split()
        chunks = []
        step = max(1, max_words - overlap_words)
        for i in range(0, len(words), step):
            chunk_words = words[i:i + max_words]
            if len(chunk_words) >= min_words:
                chunks.append(" ".join(chunk_words))
        return chunks
    
    chunks = []
    current_chunk = []
    current_word_count = 0
    
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        
        sentence_word_count = _count_words(sentence)
        
        # If adding this sentence exceeds max_words, finalize current chunk
        if current_chunk and (current_word_count + sentence_word_count > max_words):
            chunk_text = " ".join(current_chunk)
            chunk_word_count = _count_words(chunk_text)
            
            if chunk_word_count >= min_words:
                chunks.append(chunk_text)
            
            # Create overlap: keep last N words from current chunk
            if overlap_words > 0 and current_chunk:
                overlap_sentences = []
                overlap_count = 0
                
                for sent in reversed(current_chunk):
                    sent_words = _count_words(sent)
                    if overlap_count + sent_words <= overlap_words:
                        overlap_sentences.insert(0, sent)
                        overlap_count += sent_words
                    else:
                        break
                
                current_chunk = overlap_sentences
                current_word_count = overlap_count
            else:
                current_chunk = []
                current_word_count = 0
        
        # Add sentence to current chunk
        current_chunk.append(sentence)
        current_word_count += sentence_word_count
    
    # Add final chunk
    if current_chunk:
        chunk_text = " ".join(current_chunk)
        if _count_words(chunk_text) >= min_words:
            chunks.append(chunk_text)
    
    logger.debug(
        f"Chunked {total_words} words into {len(chunks)} chunks",
        extra={
            "input_words": total_words,
            "output_chunks": len(chunks),
            "max_words": max_words,
            "overlap_words": overlap_words,
        }
    )
    
    return chunks