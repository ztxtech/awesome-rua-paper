# Curation Guide

The goal is a useful, verifiable index, not a feed of everything adjacent to robotics. Curation decisions should be explainable from the entry, its URL, and the taxonomy.

## What Counts as RUA

**Robot-Use Agents (RUA)** are systems in which foundation-model agents use tools, code, reusable skills, or execution feedback to operate a robot. The agent may plan a task, call an interface, write or repair a controller, inspect observations, or use a learned skill as part of a larger loop. The key distinction is that a model is using the robot as a tool, rather than only emitting one end-to-end action prediction.

The scope also includes full-duplex models and real-time scheduling systems that make robot use practical: concurrent listening, speaking, seeing, and acting; turn-taking and interruption; streaming perception; asynchronous background work; and architectures that coordinate several clocks or transport layers.

### Include

- RUA papers, systems, projects, benchmarks, datasets, surveys, and technical reports.
- Agent harnesses and interfaces that let a model call robot skills, tools, or controllers.
- Full-duplex, real-time, streaming, or omni models when the work is directly relevant to robot interaction or voice-controlled embodied agents.
- Scheduling, protocol bridging, WebRTC, asynchronous execution, and cloud-edge infrastructure for real-time robot agents.
- Demos, launch notes, talks, and well-evidenced social posts that introduce a substantial system or result.
- Human-robot interaction work with a clear real-time or agentic component.

### Exclude

- Generic manipulation, control, SLAM, or VLA papers with no agentic tool, code, planning, or execution-feedback loop, unless they are explicitly included as supporting full-duplex or scheduling work.
- General-purpose LLM, computer-use, or voice-agent material with no meaningful robotics connection or reusable scheduling insight.
- Marketing pages, listicles, reposts, or news items without a primary source or concrete artifact.
- Duplicate URLs, duplicate arXiv versions, near-duplicate announcements, and papers that are withdrawn or inaccessible.
- Work whose only evidence is a broken link, an unverifiable date, or a source that cannot establish the claimed venue.

## Evidence Standard

Every entry needs:

1. A real, public, primary URL that resolves to the item or an authoritative venue/publisher page.
2. An accurate first-public date in `YYYY-MM-DD`. Use the arXiv v1, conference publication, publisher, official blog, post, or video publication date; do not substitute a later aggregation or repost date.
3. A venue and `venue_type` supported by evidence. If a paper is on arXiv without verified formal acceptance, use `venue: arXiv` and `venue_type: preprint`.
4. A title and author list transcribed from the source. Prefer the full author list when readily available; when truncating, use `et al.` consistently.
5. A neutral TLDR that reflects what the source actually claims or provides.
6. Tags that describe the item, not adjacent projects or keywords found only in a list.

When sources disagree about a date or venue, prefer the primary publication record over aggregators, and note the uncertainty in the pull-request discussion rather than guessing. A citation count or heat score is snapshot data, not evidence of quality.

## Source Classification

Classify by where the item appeared, not by its topic. A blog post about a paper is a `blog` entry unless the primary URL is the paper itself.

| Item | `source_type` | `kind` | Typical `venue_type` |
| --- | --- | --- | --- |
| Peer-reviewed journal article | `journal` | `paper` | `journal` |
| arXiv or technical-report preprint | `journal` | `paper` | `preprint` |
| Conference proceedings paper | `conference` | `paper` | `conference` |
| Workshop paper | `conference` | `paper` | `workshop` |
| Lab or company blog post | `blog` | `blog` | `blog` |
| Detailed technical report | `blog` | `report` | `report` |
| Project or repository write-up | `blog` | `project` | `project` |
| Model or system announcement | `blog` | `model` | `model` |
| News article | `blog` | `news` | `news` |
| X/Twitter, Hacker News, Reddit, or forum post | `social` | `post` | `social` |
| YouTube, Bilibili, or other video | `video` | `video` | `video` |

The exact compatibility rules are enforced by `src/rua_awesome/models.py`:

- `journal`: `kind: paper`; `venue_type: journal | preprint`.
- `conference`: `kind: paper`; `venue_type: conference | workshop`.
- `blog`: `kind: blog | report | project | model | news`; `venue_type: blog | report | project | model | news`.
- `social`: `kind: post`; `venue_type: social`.
- `video`: `kind: video`; `venue_type: video`.

Use the item's canonical URL as `url`. Put additional code, project, video, dataset, weights, social, or talk links in `links` using only the supported keys.

## Date, Citation, and Metadata Rules

- Quote dates in YAML: `date: "2026-12-16"`. An unquoted YAML date can be parsed as a date object and is rejected by the validator.
- Dates must be on or after 2000-01-01 and cannot be more than one day in the future relative to the validation date.
- Do not use a conference deadline, camera-ready date, or repost date as the first public date.
- Do not put citation counts, heat scores, or signal fields in entry YAML. They belong to `data/metrics.yml` and are maintained by automation.
- A manual citation correction is a maintainer action in the metrics data model (`citations.source: manual`); automated refresh must preserve manual citation values. Use the correction form to report suspected errors.
- A DOI is optional and must begin with `10.`; an arXiv id is optional and must be a valid identifier without an unnecessary version suffix in curated entries. Both are omitted when not verified.

## Featured Criteria

`featured: true` is reserved for a small set of entries that are especially useful anchors for a reader of the collection. Typical reasons include:

- an original definition, taxonomy, or widely used system for robot-use agents;
- a substantial new architecture, benchmark, dataset, or open release with clear evidence;
- an important full-duplex or real-time scheduling contribution that changes how robot-use systems are built;
- a high-quality primary explanation or demonstration that is likely to remain useful.

Featured status is editorial, not a ranking. A high heat score, popular X post, or large citation count alone does not justify it. A new launch can be featured when it is a primary source with a clear technical contribution and enough evidence to review.

## TLDR Style Guide

A TLDR is one neutral sentence, 30–450 characters, ending with a period. Write what the item does, introduces, measures, or explains. Avoid `we`, marketing adjectives, calls to action, and unsupported claims.

Good:

- "The paper describes a robot-use agent that writes executable control programs and repairs them using execution feedback."
- "The project provides an open protocol bridge for streaming commands from a language agent to a robot arm over WebRTC."
- "The post summarizes a full-duplex voice model that handles interruptions while running background tool calls."
- "The benchmark compares planning, code generation, and skill orchestration across tabletop manipulation tasks."

Bad:

- "🚀 This revolutionary breakthrough will change robotics forever!" (hype and no content).
- "The authors propose a novel, state-of-the-art framework." (empty evaluation language).
- "We built an amazing agent and you should try it today." (first person, marketing, no concrete behavior).
- "A robot paper about agents." (too short, not informative, and does not end with a period).
- "First sentence. Second sentence. Third sentence." (the editorial style is one sentence, even though the validator allows up to three punctuation marks).

Use concrete verbs: *writes*, *calls*, *schedules*, *learns from*, *evaluates*, *releases*, *summarizes*. If the source is a discussion post, describe the claim or question without presenting it as established fact.

## Tag Selection and Priority

Tags are ordered and the README shows the first four. Put the most useful identifier first:

1. One or more `topic/*` tags describing the central research topic. The first tag should be the best single description, often `topic/robot-use-agents` for an RUA system or `topic/voice-agents` for a general full-duplex voice model.
2. An `interface/*` tag when the item specifies how the agent acts (`generated-code`, `tool-calls`, `skill-orchestration`, `native-stack`, `direct-control`, `visual-interface`, or `motion-primitives`).
3. A `media/*` tag for full-duplex, streaming, turn-taking, interruption, latency, audio, voice, or video properties.
4. A `system/*` tag for scheduling, asynchronous execution, three-clock streaming, protocol bridging, WebRTC, serving, or routing.
5. An `artifact/*` tag for the form of the item (`paper`, `article`, `model`, `system`, `benchmark`, `dataset`, `open-source`, `open-weights`, `survey`, `tutorial`, `framework`, `position`, or `demo`).
6. A `platform/*` tag when the platform is known. It is required for `social` and `video`, and useful for blog and repository entries.

Use 1–10 tags; a practical editorial target is 3–8. Every entry needs at least one `topic/*`; social and video entries also need a `platform/*`. Reuse existing taxonomy terms instead of inventing near-duplicates. Do not add a tag merely because a word appears in the abstract; the tag must help a reader find the item by a real dimension.

## Citations, Social Heat, and Caveats

Citation counts come from Semantic Scholar or OpenAlex and may lag publication, miss preprints, or differ by index. Social signals come from GitHub, Hacker News, Reddit, X/Twitter via FxTwitter, YouTube, Bilibili, and Hugging Face. They change over time and are refreshed on a schedule.

The heat score is a weighted logarithmic summary of those signals. It makes popular items easier to discover, but:

- a large audience or launch-day burst is not evidence of technical quality;
- platforms have different scales, and a video view is not comparable to a GitHub star;
- hot scores decay only when the underlying signal snapshot changes; the score is not a time-decayed ranking;
- missing data is not zero quality, and a platform outage can temporarily undercount an entry;
- citation counts are often zero for new work and should not be read as a verdict.

Use citations and heat as filters and context, not as substitutes for reading the source or applying the inclusion rules.

## Corrections, Removals, and Language

Use the **Report a correction** issue form for a wrong date, citation, heat snapshot, TLDR, tag, or link. Include the entry URL or id and a public evidence URL. Maintainers verify the evidence, update the canonical YAML or metrics record, and rerun validation and the relevant automation. A correction that changes the item's scope may instead be a removal proposal.

Remove an entry when it is out of scope, duplicated, withdrawn, inaccessible and not recoverable, or so inaccurate that the primary source cannot support it. Preserve the reason in the pull request and avoid deleting history silently. If a URL changes, prefer updating `url` and preserving the old location in the pull-request discussion; if an item returns, stale metrics can be reused by id.

The dataset is primarily English-language for discoverability. Keep the source's original title when it is the recognizable title; an established English title may also be used. Write TLDRs in concise English, even when the primary item is in another language, so the generated README remains readable to an international audience. Set `language` to the item's primary language code (for example `en`, `zh`) and keep author and venue names in their published form.
