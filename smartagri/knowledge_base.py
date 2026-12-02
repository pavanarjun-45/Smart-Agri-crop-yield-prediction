from dataclasses import dataclass
import re


@dataclass(frozen=True)
class KnowledgeEntry:
    title: str
    keywords: tuple[str, ...]
    answer: str
    source_title: str
    source_url: str


KNOWLEDGE_ENTRIES = (
    KnowledgeEntry(
        title="Soil information and field-specific fertilizer advice",
        keywords=(
            "soil",
            "soil health",
            "soil test",
            "fertilizer",
            "fertiliser",
            "nutrient",
            "npk",
        ),
        answer=(
            "SmartAgri cannot determine your plot's nutrient status: the "
            "supplied yield model has no soil measurements. FAO describes "
            "soil-information systems as drawing on field surveys, remote "
            "sensing and environmental data, expert input, and laboratory "
            "analysis. For a plot-specific fertilizer plan, arrange local "
            "soil testing and review the report with Karnataka agricultural "
            "extension staff. This assistant does not guess nutrient doses."
        ),
        source_title="FAO Global Soil Partnership — Soil data",
        source_url="https://www.fao.org/global-soil-partnership/soil-data/en",
    ),
    KnowledgeEntry(
        title="Integrated pest management",
        keywords=(
            "pest",
            "pests",
            "insect",
            "insects",
            "disease",
            "diseases",
            "spray",
            "spraying",
            "pesticide",
            "pesticides",
            "fungus",
            "fungal",
            "symptom",
            "symptoms",
        ),
        answer=(
            "FAO defines integrated pest management (IPM) as considering "
            "available pest-control techniques and combining suitable "
            "measures to keep interventions and pesticide use at "
            "economically justified levels while reducing risks to human "
            "health and the environment. This assistant cannot diagnose a "
            "crop from symptoms or images and will not recommend a chemical "
            "or dose. Ask a local KVK or agricultural extension officer to "
            "identify the problem before acting."
        ),
        source_title="FAO — Integrated Pest Management",
        source_url=(
            "https://www.fao.org/agriculture/crops/thematic-sitemap/"
            "theme/pests/ipm/en/"
        ),
    ),
)


def _normalize(text):
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def find_answer(question):
    normalized_question = f" {_normalize(question)} "
    matches = []
    for entry in KNOWLEDGE_ENTRIES:
        for keyword in entry.keywords:
            normalized_keyword = f" {_normalize(keyword)} "
            if normalized_keyword in normalized_question:
                matches.append((len(normalized_keyword), entry))
    return max(matches, default=(0, None), key=lambda match: match[0])[1]
