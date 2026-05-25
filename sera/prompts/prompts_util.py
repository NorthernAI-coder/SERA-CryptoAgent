"""Utility class for dynamic prompt selection based on query embeddings."""

import os
from typing import Any

import numpy as np
import structlog
from sera.embeddings import \
    get_fireworks_embeddings_client
from sera.prompts.prompts_map import (
    CATEGORY_PROMPTS_MAP, get_all_categories, get_full_prompt)

_FIREWORKS_DEDICATED_QWEN_3_EMBEDDING_8B_MODEL_NAME =  os.getenv("FIREWORKS_DEDICATED_QWEN_3_EMBEDDING_8B_MODEL_NAME","fireworks/qwen3-embedding-8b") # pylint: disable=line-too-long

logger = structlog.stdlib.get_logger(__name__)


class PromptsUtil:
    """
    Utility class for dynamic prompt selection using embeddings and cosine similarity.

    This class:
    1. Uses lazy initialization - embeddings are computed on first use
    2. Computes query embeddings on demand
    3. Uses cosine similarity to select the most relevant category
    4. Returns the full prompt (BASE_PROMPT + category-specific prompt)

    Usage:
        # Simple - just instantiate and use!
        prompts_util = PromptsUtil()
        prompt = await prompts_util.get_final_prompt("What's the price of Bitcoin?")

        # Or use the global singleton
        prompts_util = await get_prompts_util()
    """

    def __init__(self, model: str = "fireworks/qwen3-embedding-8b"):
        """
        Initialize PromptsUtil with lazy loading.

        Embeddings are computed automatically on first call to get_final_prompt()
        or get_category_for_query().

        Args:
            model: The embedding model to use (default: fireworks/qwen3-embedding-8b)

        Example:
            prompts_util = PromptsUtil()
            # That's it! No need to call initialize_embeddings() manually.
        """
        self.model = model
        self.embeddings_client = get_fireworks_embeddings_client()
        self.category_embeddings: dict[str, np.ndarray] = {}
        self.categories = get_all_categories()
        self._initialized = False

        logger.info("Initializing PromptsUtil with %d categories", len(self.categories))

    async def initialize_embeddings(self) -> None:
        """
        Pre-compute embeddings for all category descriptions.
        Called automatically by create() method.
        """
        if self._initialized:
            logger.info("Embeddings already initialized, skipping...")
            return
        try:
            # Collect all descriptions with instructional prefix
            descriptions = []
            category_order = []

            for category in self.categories:
                category_info = CATEGORY_PROMPTS_MAP[category]
                # Add instructional prefix for better embedding quality
                # This helps the model understand this is a category description for classification
                prefixed_description = (
                    f"Represent this category for crypto query classification: "
                    f"{category_info['description']}"
                )
                descriptions.append(prefixed_description)
                category_order.append(category)

            # Get embeddings for all descriptions in one batch call
            response = await self.embeddings_client.get_embeddings(
                query=descriptions, model=self.model
            )

            if response["status"] != "success":
                logger.error(
                    "Failed to get embeddings: %s", response.get("error_message")
                )
                raise Exception(
                    f"Embedding initialization failed: {response.get('error_message')}"
                )

            # Store embeddings mapped to categories
            embeddings_data = response["result"]["data"]
            for idx, category in enumerate(category_order):
                embedding_vector = np.array(embeddings_data[idx]["embedding"])
                self.category_embeddings[category] = embedding_vector

            self._initialized = True
            logger.info(
                "Successfully initialized embeddings for %d categories",
                len(self.category_embeddings),
            )

        except Exception as e:
            logger.error("Error initializing embeddings: %s", str(e), exc_info=True)
            raise e

    async def _get_query_embedding(self, query: str) -> np.ndarray:
        """
        Get embedding vector for a user query.

        Args:
            query: User's query string

        Returns:
            Numpy array containing the query embedding
        """
        try:
            # Add instructional prefix for better embedding quality
            # This helps the model understand this is a user query to be classified
            prefixed_query = f"Classify this crypto user query: {query}"

            response = await self.embeddings_client.get_embeddings(
                query=prefixed_query, model=self.model
            )

            if response["status"] != "success":
                logger.error(
                    "Failed to get query embedding: %s", response.get("error_message")
                )
                raise Exception(
                    f"Query embedding failed: {response.get('error_message')}"
                )

            embedding_vector = np.array(response["result"]["data"][0]["embedding"])
            return embedding_vector

        except Exception as e:
            logger.error(
                "Error getting query embedding for query: %s, exception: %s",
                query[:100],  # Log first 100 chars
                str(e),
                exc_info=True,
            )
            raise e

    def _compute_cosine_similarity(self, vec1: np.ndarray, vec2: np.ndarray) -> float:
        """
        Compute cosine similarity between two vectors.

        Args:
            vec1: First vector
            vec2: Second vector

        Returns:
            Cosine similarity score (0 to 1)
        """
        # Normalize vectors
        vec1_norm = vec1 / np.linalg.norm(vec1)
        vec2_norm = vec2 / np.linalg.norm(vec2)

        # Compute dot product (cosine similarity)
        similarity = np.dot(vec1_norm, vec2_norm)

        return float(similarity)

    async def _select_best_category(
        self, query: str
    ) -> tuple[str, float, dict[str, float]]:
        """
        Select the best matching category for a given query.

        Args:
            query: User's query string

        Returns:
            Tuple of (best_category, best_similarity_score, all_scores)
        """
        if not self.category_embeddings:
            raise Exception(
                "Embeddings not initialized. Call initialize_embeddings() first."
            )

        # Get query embedding
        query_embedding = await self._get_query_embedding(query)

        # Compute similarities with all categories
        similarities: dict[str, float] = {}
        for category, category_embedding in self.category_embeddings.items():
            similarity = self._compute_cosine_similarity(
                query_embedding, category_embedding
            )
            similarities[category] = similarity

        # Find best match
        best_category = max(similarities, key=similarities.get)
        best_score = similarities[best_category]

        logger.info(
            "Selected category '%s' with similarity %.4f for query: %s",
            best_category,
            best_score,
            query[:100],  # Log first 100 chars of query
        )

        return best_category, best_score, similarities

    async def get_final_prompt(
        self, query: str, return_metadata: bool = False
    ) -> str | dict[str, Any]:
        """
        Get the final prompt based on query similarity to category descriptions.

        This method:
        1. Initializes embeddings if not already done (lazy initialization)
        2. Computes embedding for the user query
        3. Calculates cosine similarity with all category embeddings
        4. Selects the category with highest similarity
        5. Returns BASE_PROMPT + selected category prompt

        Args:
            query: User's query string
            return_metadata: If True, returns dict with prompt and metadata

        Returns:
            If return_metadata=False: The complete prompt string
            If return_metadata=True: Dict containing:
                - prompt: The complete prompt string
                - selected_category: The selected category key
                - similarity_score: The similarity score
                - all_scores: Dict of all category similarity scores
                - category_name: Human-readable category name
        """
        try:
            # Lazy initialization - initialize embeddings if not already done
            if not self._initialized:
                await self.initialize_embeddings()

            # Select best category
            best_category, best_score, all_scores = await self._select_best_category(
                query
            )

            # Get the full prompt
            final_prompt = get_full_prompt(best_category)

            if return_metadata:
                category_info = CATEGORY_PROMPTS_MAP[best_category]
                return {
                    "prompt": final_prompt,
                    "selected_category": best_category,
                    "similarity_score": best_score,
                    "all_scores": all_scores,
                    "category_name": category_info["category_name"],
                }

            return final_prompt

        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.error(
                "Error getting final prompt for query: %s, exception: %s",
                query[:100],  # Log first 100 chars
                str(e),
                exc_info=True,
            )
            # Fallback to default category
            logger.warning("Falling back to default_general_analysis category")
            return get_full_prompt("default_general_analysis")

    async def get_category_for_query(self, query: str) -> dict[str, Any]:
        """
        Get the best matching category and metadata for a query without the full prompt.

        Args:
            query: User's query string

        Returns:
            Dict containing:
                - category: The selected category key
                - category_name: Human-readable category name
                - similarity_score: The similarity score
                - all_scores: Dict of all category similarity scores
        """
        try:
            # Lazy initialization - initialize embeddings if not already done
            if not self._initialized:
                await self.initialize_embeddings()

            best_category, best_score, all_scores = await self._select_best_category(
                query
            )
            category_info = CATEGORY_PROMPTS_MAP[best_category]

            return {
                "category": best_category,
                "category_name": category_info["category_name"],
                "similarity_score": best_score,
                "all_scores": all_scores,
            }

        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.error(
                "Error getting category for query: %s, exception: %s",
                query[:100],  # Log first 100 chars
                str(e),
                exc_info=True,
            )
            return {
                "category": "default_general_analysis",
                "category_name": "General Analysis",
                "similarity_score": 0.0,
                "all_scores": {},
                "error": str(e),
            }

    async def get_category_prompt(
        self, query: str, return_metadata: bool = False
    ) -> str | dict[str, Any]:
        """
        Get the category-specific prompt (without BASE_PROMPT) based on query similarity.

        This method:
        1. Initializes embeddings if not already done (lazy initialization)
        2. Computes embedding for the user query
        3. Calculates cosine similarity with all category embeddings
        4. Selects the category with highest similarity
        5. Returns ONLY the category-specific prompt (not BASE_PROMPT + category prompt)

        Args:
            query: User's query string
            return_metadata: If True, returns dict with prompt and metadata

        Returns:
            If return_metadata=False: The category-specific prompt string only
            If return_metadata=True: Dict containing:
                - prompt: The category-specific prompt string
                - selected_category: The selected category key
                - similarity_score: The similarity score
                - all_scores: Dict of all category similarity scores
                - category_name: Human-readable category name
        """
        try:
            # Lazy initialization - initialize embeddings if not already done
            if not self._initialized:
                await self.initialize_embeddings()

            # Select best category
            best_category, best_score, all_scores = await self._select_best_category(
                query
            )

            # Get category info
            category_info = CATEGORY_PROMPTS_MAP[best_category]
            category_prompt = category_info["prompt"]

            if return_metadata:
                return {
                    "prompt": category_prompt,
                    "selected_category": best_category,
                    "similarity_score": best_score,
                    "all_scores": all_scores,
                    "category_name": category_info["category_name"],
                }

            return category_prompt

        except Exception as e:  # pylint: disable=broad-exception-caught
            logger.error(
                "Error getting category prompt for query: %s, exception: %s",
                query[:100],  # Log first 100 chars
                str(e),
                exc_info=True,
            )
            # Fallback to default category
            logger.warning("Falling back to default_general_analysis category")
            default_info = CATEGORY_PROMPTS_MAP["default_general_analysis"]
            return default_info["prompt"]


# Global instance for singleton pattern
_GLOBAL_PROMPTS_UTIL: PromptsUtil | None = None


def get_prompts_util() -> PromptsUtil:
    """
    Get or create the global PromptsUtil instance (singleton pattern).
    Embeddings are lazily initialized on first use.

    Returns:
        PromptsUtil instance (embeddings will be initialized on first query)

    Example:
        prompts_util = get_prompts_util()
        prompt = await prompts_util.get_final_prompt("What's the price of Bitcoin?")
    """
    global _GLOBAL_PROMPTS_UTIL

    if _GLOBAL_PROMPTS_UTIL is None:
        _GLOBAL_PROMPTS_UTIL = PromptsUtil(_FIREWORKS_DEDICATED_QWEN_3_EMBEDDING_8B_MODEL_NAME)

    return _GLOBAL_PROMPTS_UTIL
