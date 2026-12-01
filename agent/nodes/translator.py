from rag.cache import get_cached_translation, set_cached_translation
import config as persona
from llm import rag_llm
from logging_setup import get_logger
from state import State

logger = get_logger(__name__)

def translate_node(state: State) -> dict:
    text = state["raw_extracted_text"] or ""
    cached = get_cached_translation(text)
    if cached:
        logger.info("Translation cache hit (language=%s)", cached["language"])
        return {
            "source_language": cached["language"],
            "translated_text": cached["translated"],
            "translation_confidence": cached["confidence"],
        }
    prompt = f"""{persona.load_persona("translator")}
        Identify the language of the text below and translate it to English.
        Respond in exactly this format with no extra commentary:
        LANGUAGE: <two-letter ISO 639-1 code>
        CONFIDENCE: <a number between 0 and 1 reflecting your translation confidence>
        TRANSLATION:
        <the full English translation>
        Text:
        {text}
    """
    content = rag_llm.invoke(prompt).content
    language = content.split("LANGUAGE:")[1].split("\n")[0].strip()
    confidence = float(content.split("CONFIDENCE:")[1].split("\n")[0].strip())
    translation = content.split("TRANSLATION:")[1].strip()

    set_cached_translation(text, language, translation, confidence)
    logger.info("Translated from %s (confidence=%.2f)", language, confidence)

    return {"source_language": language, "translated_text": translation, "translation_confidence": confidence}