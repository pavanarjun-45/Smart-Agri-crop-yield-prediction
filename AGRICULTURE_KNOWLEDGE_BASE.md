# SmartAgri Local Agriculture Knowledge Base

The assistant is a deterministic keyword lookup over a small set of reviewed
answers. It does not call an LLM, invent responses, diagnose crops, recommend
chemical products or doses, or provide live weather and market information.
It currently matches English questions only. Questions outside the listed
topics receive an explicit no-match response.

## Soil information

The answer explains that SmartAgri's yield model has no soil measurements and
cannot estimate plot-level nutrient status. It recommends local soil testing
and review with agricultural extension staff rather than guessing fertilizer
doses.

Source: [FAO Global Soil Partnership — Soil data](https://www.fao.org/global-soil-partnership/soil-data/en).
The FAO page describes soil information as compiled using field surveys,
remote sensing and environmental data, expert opinion, and laboratory
analysis. The app's recommendation to seek a plot-specific soil test is a
cautious next step, not a fertilizer prescription from FAO.

## Integrated pest management

The answer summarizes FAO's definition of integrated pest management (IPM):
consider available control techniques and combine appropriate measures to
keep interventions and pesticide use at economically justified levels while
reducing risks to human health and the environment. The assistant does not
identify symptoms or images and does not prescribe a pesticide or dose.

Source: [FAO — Integrated Pest Management](https://www.fao.org/agriculture/crops/thematic-sitemap/theme/pests/ipm/en/).

## Extending the knowledge base

Add a `KnowledgeEntry` in `smartagri/knowledge_base.py` only when its answer
can be supported by a stable, authoritative source. Keep the answer narrow,
include the source title and URL, and add tests for both a matching question
and a question that must remain out of scope. Prefer Karnataka agricultural
universities, Krishi Vigyan Kendras, ICAR, or government sources for regional
guidance. Do not add location-specific rates, diagnoses, forecasts, or
recommendations without validated local evidence.
