"""Source Verification Layer (PS2).

Checks each claim against the trusted LOCAL reference corpus. Two signals are
combined and BOTH matter:

  * MiniLM cosine similarity - does the corpus say something about this?
  * keyword grounding        - do the claim's actual content words appear in the
                               matched evidence?

The technical documentation is explicit that semantic similarity alone must never
be treated as proof of factual correctness: "O(1) space" and "O(n) space" embed
almost identically, so a similarity-only checker would wave through a wrong
complexity claim. Requiring lexical grounding as well is what catches it.

Those two signals say the corpus talks about the same thing in the same words.
They cannot say whether it AGREES: "TCP is a connectionless protocol" matches the
entry stating TCP is connection-oriented on both. So when the local entailment
model is available, a factual claim is "supported" only if a corpus sentence about
the same subject entails it, and "contradicted" if such a sentence says the
opposite. Similarity and keywords then only choose which sentences are read.

Absence of evidence is not evidence of falsehood. A claim the corpus cannot speak
to is marked `unsupported` and routed to REVIEW - never called false.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from ..config import settings


from ..core.embeddings import embeddings
from ..core.entailment import entailment
from ..core.storage import read_json
from ..core.text_utils import content_tokens, keyword_grounding, light_stem, split_sentences
from ..schemas import Claim, EvidenceItem
from .response_analyzer import _CITATION_RE

logger = logging.getLogger(__name__)


@dataclass
class CorpusEntry:
    id: str
    title: str
    text: str
    domain: str
    source: str
    tags: list[str] = field(default_factory=list)

    @property
    def searchable(self) -> str:
        return f"{self.title}. {self.text}"


class ReferenceCorpus:
    """The local grounding knowledge base, loaded once and cached."""

    def __init__(self) -> None:
        self._entries: list[CorpusEntry] | None = None

    def load(self, force: bool = False) -> list[CorpusEntry]:
        if self._entries is not None and not force:
            return self._entries

        raw = read_json("reference_corpus.json", {"entries": []})
        entries: list[CorpusEntry] = []
        for item in raw.get("entries", []):
            if not item.get("text"):
                continue
            entries.append(
                CorpusEntry(
                    id=str(item.get("id", f"entry-{len(entries)}")),
                    title=str(item.get("title", "")),
                    text=str(item["text"]),
                    domain=str(item.get("domain", "general")),
                    source=str(item.get("source", "local reference corpus")),
                    tags=list(item.get("tags", [])),
                )
            )
        self._entries = entries
        logger.info("Loaded %d reference corpus entries", len(entries))
        return entries

    def stats(self) -> dict[str, Any]:
        entries = self.load()
        domains: dict[str, int] = {}
        for e in entries:
            domains[e.domain] = domains.get(e.domain, 0) + 1
        return {"entry_count": len(entries), "domains": domains}

    def reset(self) -> None:
        self._entries = None


corpus = ReferenceCorpus()


@dataclass
class ClaimVerification:
    claim: Claim
    status: str  # supported | partially_supported | unsupported | contradicted
    similarity: float
    keyword_grounding: float
    entry: CorpusEntry | None
    detail: str
    # Set when the entailment model judged the claim: the corpus sentence it was
    # judged against, and what conflicted when the status is "contradicted".
    evidence_sentence: str | None = None
    conflict: str | None = None
    judged_by: str = "similarity"

    @property
    def supported(self) -> bool:
        return self.status == "supported"


_CHECKABLE = {"factual", "answer", "citation"}
_BIG_O_RE = re.compile(r"o\(\s*([^)]{1,20}?)\s*\)", re.I)
# A number with thousands separators ("299,792,458") is ONE number: read digit group by
# digit group, "300,000 km" and "150,000 km" both committed to "000" and looked alike.
_NUMBER_RE = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?![\d,])(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")


def _specifics(text: str) -> tuple[set[str], set[str]]:
    """(Big-O terms, other numbers) a sentence commits to."""
    big_o = {re.sub(r"[\s*]", "", m.lower()) for m in _BIG_O_RE.findall(text)}
    return big_o, {n.replace(",", "") for n in _NUMBER_RE.findall(_BIG_O_RE.sub(" ", text))}


def _states_the_same_specifics(claim: str, sentence: str) -> bool:
    """Every complexity and number in the claim must be in the sentence that supports
    it. The entailment model reads "32 bits" and "128 bits" as near-equivalent."""
    claim_o, claim_n = _specifics(claim)
    sent_o, sent_n = _specifics(sentence)
    return claim_o <= sent_o and claim_n <= sent_n


def _words(text: str) -> set[str]:
    """Stemmed content words, without numbers or complexity terms."""
    return {light_stem(t) for t in content_tokens(_BIG_O_RE.sub(" ", text)) if not any(ch.isdigit() for ch in t)}


def _numeric_contradiction_is_about_the_claim(claim: str, sentence: str) -> bool:
    """The entailment model calls almost any pair of sentences with different numbers a
    contradiction: "Water freezes at 0 degrees Celsius" against "Water ... boils at 100
    degrees Celsius" scored 0.99. When the two state different specifics, the
    contradiction is only about the claim if, apart from the specifics, one statement is
    contained in the other - the number is then the only thing that differs."""
    if _states_the_same_specifics(claim, sentence):
        return True
    wc, ws = _words(claim), _words(sentence)
    return bool(wc and ws) and (wc <= ws or ws <= wc)


# "The mean is less sensitive to outliers than the median" and "The median is more robust
# to outliers than the mean" compare the same two things in the opposite order. Whether
# that agrees depends on what the two comparatives mean, which the entailment model gets
# wrong (it scored this false claim as entailed at 0.92).
_THAN_RE = re.compile(r"\bthan\b", re.I)


def _compared(text: str) -> tuple[str, set[str]] | None:
    """(subject, {things it is compared with}) for an "A ... than B" statement, else None."""
    parts = _THAN_RE.split(text, maxsplit=1)
    if len(parts) != 2:
        return None
    left, right = content_tokens(parts[0]), content_tokens(re.split(r"[,.;:]|\bbecause\b", parts[1])[0])
    if not left or not right:
        return None
    return light_stem(left[0]), {light_stem(t) for t in right}


def _swapped_comparison(claim: str, sentence: str) -> bool:
    """Do the claim and the sentence compare the same two things in the opposite order?"""
    a, b = _compared(claim), _compared(sentence)
    if a is None or b is None:
        return False
    (subj_a, objs_a), (subj_b, objs_b) = a, b
    return subj_a != subj_b and subj_a in objs_b and subj_b in objs_a


# A corpus sentence that opens with a pronoun ("It lowers blood glucose ...") is about the
# subject of the sentence before it. Read on its own it has no subject, so it was never
# chosen as evidence about that subject - and "Insulin raises blood glucose" was never
# compared with the sentence that says the opposite. The pronoun is replaced by the earlier
# sentence's subject when that subject is unambiguous ("Insulin is a hormone ...");
# otherwise the sentence is left as it is. The earlier sentence itself is NOT prepended:
# given both, the model entailed "the library opens on Sundays" from "opens at 9 am".
_PRONOUN_LEAD_RE = re.compile(r"^(?:It|They)\b(?!\s+(?:is|are)\s+(?:not\s+)?(?:possible|important|common|necessary|useful|likely)\b)")
_SUBJECT_NP_RE = re.compile(r"^((?:(?:The|A|An)\s+)?[A-Z][\w'-]*(?:\s+[a-z][\w'-]*){0,3}?)\s+(?:is|are|was|were|has|have)\b")


def _resolved_sentences(text: str) -> list[str]:
    out: list[str] = []
    subject: str | None = None
    for sentence in split_sentences(text):
        lead = _PRONOUN_LEAD_RE.match(sentence)
        if lead and subject:
            out.append(subject + sentence[lead.end():])
            continue
        out.append(sentence)
        m = _SUBJECT_NP_RE.match(sentence)
        subject = m.group(1) if m else None
    return out


def _judge_by_entailment(
    claim: Claim, entries: list[CorpusEntry | None]
) -> ClaimVerification | None:
    """Decide support from what the corpus sentences about the claim's subject say.

    Returns None when there is nothing to read (no sentence about the same subject
    is close enough), which leaves the claim to the similarity rule - capped below
    "supported", because nothing confirmed it.
    """
    from .contradiction import complexity_conflict  # local import avoids a cycle

    pool = [(e, sent) for e in entries if e is not None for sent in _resolved_sentences(e.text)]
    tokens = content_tokens(claim.text)
    if not pool or not tokens:
        return None
    subject = light_stem(tokens[0])
    sentences = [sent for _, sent in pool]
    sims = embeddings.similarity_matrix([claim.text], sentences)[0]
    read = [
        (pool[i][0], sentences[i], float(sims[i]))
        for i in range(len(sentences))
        if float(sims[i]) >= settings.entailment_min_similarity
        and any(light_stem(t) == subject for t in content_tokens(sentences[i]))
    ]
    if not read:
        return None
    read.sort(key=lambda r: -r[2])
    read = read[:6]

    def result(status: str, entry, sentence: str, sim: float, detail: str, conflict: str | None = None):
        return ClaimVerification(
            claim=claim, status=status, similarity=round(sim, 4),
            keyword_grounding=round(keyword_grounding(claim.text, sentence), 4),
            entry=entry, detail=detail, evidence_sentence=sentence, conflict=conflict,
            judged_by="entailment",
        )

    # A stated complexity is compared by rule: the model cannot read Big-O.
    for entry, sentence, sim in read:
        reason = complexity_conflict(claim.text, sentence)
        if reason:
            return result("contradicted", entry, sentence, sim,
                          f"conflicts with '{entry.title}' ({entry.source}): {reason}", reason)

    scores = entailment.judge([sentence for _, sentence, _ in read], claim.text)
    threshold = settings.entailment_decision_min
    supporting = [
        (r, ent) for r, (ent, _con) in zip(read, scores)
        # `claim_support_threshold` still gates support: a sentence that is not close
        # enough to the claim cannot confirm it, whatever the model says.
        if ent >= threshold and r[2] >= settings.claim_support_threshold
        and _states_the_same_specifics(claim.text, r[1])
        and not _swapped_comparison(claim.text, r[1])
    ]
    opposing = [
        (r, con) for r, (_ent, con) in zip(read, scores)
        if con >= threshold
        and not _swapped_comparison(claim.text, r[1])
        and _numeric_contradiction_is_about_the_claim(claim.text, r[1])
    ]
    has_complexity = bool(_BIG_O_RE.search(claim.text))

    if has_complexity:
        # For a complexity claim the rule above has already compared the Big-O terms;
        # the model's "contradiction" between two complexities is not reliable.
        opposing = []
    if supporting and opposing:
        # The corpus has a sentence that agrees and one that disagrees - typically the
        # entry also describes a sibling concept (TCP next to UDP). The sentence
        # closest to the claim is the one about the claim; if it takes neither side,
        # nothing is confirmed and a person decides.
        closest = read[0]
        if any(r == closest for r, _ in supporting) and not any(r == closest for r, _ in opposing):
            opposing = []
        elif any(r == closest for r, _ in opposing) and not any(r == closest for r, _ in supporting):
            supporting = []
        else:
            (entry, sentence, sim), _ = supporting[0]
            return result("partially_supported", entry, sentence, sim,
                          f"'{entry.title}' has sentences that both agree and disagree with "
                          "this claim, so it is not confirmed")

    if supporting:
        (entry, sentence, sim), ent = max(supporting, key=lambda x: x[1])
        return result("supported", entry, sentence, sim,
                      f"entailed by '{entry.title}' ({entry.source}): \"{sentence}\" "
                      f"(entailment {ent:.2f})")
    if opposing:
        (entry, sentence, sim), con = max(opposing, key=lambda x: x[1])
        # Calling a claim wrong needs more than calling it unconfirmed. The sentence
        # must be the one closest to the claim, share most of its words, and
        # contradict it firmly - the model also reports confident "contradictions"
        # against neighbouring sentences about a sibling concept.
        if (
            (entry, sentence, sim) == read[0]
            and con >= settings.entailment_contradiction_min
            and keyword_grounding(claim.text, sentence) >= settings.entailment_contradiction_overlap
        ):
            return result("contradicted", entry, sentence, sim,
                          f"contradicted by '{entry.title}' ({entry.source}): \"{sentence}\" "
                          f"(contradiction {con:.2f})",
                          f"the entry states \"{sentence}\"")
    entry, sentence, sim = read[0]
    return result("partially_supported", entry, sentence, sim,
                  f"'{entry.title}' discusses this ({sim:.2f} similarity) but no sentence in "
                  "it confirms the claim")


def _candidate_pool(
    domain: str | None, extra_context: list[str] | None
) -> tuple[list[str], list[CorpusEntry | None]]:
    """Build the searchable text pool: caller-supplied context first, then corpus.

    Caller-supplied `source_context` is treated as trusted evidence for this request
    only - that is what PS2's API contract means by the optional source_context field.
    """
    texts: list[str] = []
    origins: list[CorpusEntry | None] = []

    for i, ctx in enumerate(extra_context or []):
        if ctx and ctx.strip():
            texts.append(ctx.strip())
            origins.append(
                CorpusEntry(
                    id=f"request-context-{i}",
                    title="Caller-supplied source context",
                    text=ctx.strip(),
                    domain=domain or "request",
                    source="source_context supplied with the request",
                )
            )

    entries = corpus.load()
    # Prefer the matching domain but never exclude the rest: a claim can legitimately
    # be grounded by an entry filed under another domain.
    if domain:
        entries = sorted(entries, key=lambda e: 0 if e.domain == domain else 1)

    for entry in entries:
        texts.append(entry.searchable)
        origins.append(entry)

    return texts, origins


# A citation claim is judged on what it says, not on its citation markup: "(Codd, 1970)",
# "[3]" and "according to RFC 793," carry no content the corpus can confirm, and left in
# they lowered the similarity and confused the entailment model, so a false claim with a
# citation attached ("Newton's second law states that force equals mass times velocity
# (Newton, 1687)") was never compared properly. And the citation itself is only confirmed
# when a trusted source names the cited work: a confirmed claim with an unknown citation
# stays "partially supported", never "supported".
_CITATION_LEAD_RE = re.compile(r"^(?:according to|as (?:stated|reported|shown|documented) (?:in|by)|per)\s+(?:the\s+)?", re.I)
_NAME_RE = re.compile(r"[A-Za-z][A-Za-z-]{2,}(?:'s)?(?:\s+\d{2,5})?")
_NOT_A_NAME = {"the", "and", "according", "stated", "reported", "shown", "documented", "per", "standard",
               "standards", "specification", "specifications", "guideline", "guidelines"}


def _without_citations(text: str) -> str:
    stripped = _CITATION_RE.sub(" ", text)
    stripped = re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\s+", " ", stripped))
    stripped = re.sub(r"[,;:]+(?=[.!?]|$)", "", stripped).strip(" ,;:")
    return stripped[0].upper() + stripped[1:] if stripped else stripped


def _cited_names(text: str) -> list[str]:
    """The lower-cased name each citation in `text` gives ("codd", "rfc 791"); "" for a
    citation that names nothing ("[3]")."""
    names = []
    for m in _CITATION_RE.finditer(text):
        body = _CITATION_LEAD_RE.sub("", m.group(0).strip("()[] "))
        found = [w for w in _NAME_RE.findall(body) if w.split()[0].lower().removesuffix("'s") not in _NOT_A_NAME]
        names.append(found[0].lower().replace("'s", "") if found else "")
    return names


def _citations_known(text: str, origins: list[CorpusEntry | None]) -> bool:
    names = _cited_names(text)
    if not names or not all(names):
        return False
    trusted = " ".join(f"{o.source} {o.text}".lower() for o in origins if o is not None)
    return all(re.search(rf"\b{re.escape(name)}\b", trusted) for name in names)


def verify_claim(
    claim: Claim,
    *,
    domain: str | None = None,
    extra_context: list[str] | None = None,
) -> ClaimVerification:
    """Ground one claim against the corpus using similarity AND keyword overlap."""
    texts, origins = _candidate_pool(domain, extra_context)
    if claim.claim_type == "citation":
        content = _without_citations(claim.text)
        if content != claim.text and len(content_tokens(content)) >= 2:
            result = verify_claim(claim.model_copy(update={"text": content}), domain=domain,
                                  extra_context=extra_context)
            result.claim = claim
            if result.status == "supported" and not _citations_known(claim.text, origins):
                result.status = "partially_supported"
                result.detail = (f"{result.detail}; but the cited source is not named by any trusted source, "
                                 "so the citation itself is not confirmed")
            return result

    if not texts:
        return ClaimVerification(
            claim=claim,
            status="unsupported",
            similarity=0.0,
            keyword_grounding=0.0,
            entry=None,
            detail="the reference corpus is empty, so no claim could be grounded",
        )

    scores = embeddings.similarity_matrix([claim.text], texts)[0]

    # Rank by the combined signal, not similarity alone, so the evidence we report is
    # the entry that actually shares vocabulary with the claim.
    ranked = sorted(
        range(len(texts)),
        key=lambda i: (0.65 * float(scores[i]) + 0.35 * keyword_grounding(claim.text, texts[i])),
        reverse=True,
    )[: max(1, settings.evidence_top_k)]

    use_entailment = claim.claim_type in _CHECKABLE and entailment.available
    if use_entailment:
        judged = _judge_by_entailment(claim, [origins[i] for i in ranked])
        if judged is not None:
            return judged

    best_idx = ranked[0]
    similarity = float(scores[best_idx])
    grounding = keyword_grounding(claim.text, texts[best_idx])
    entry = origins[best_idx]

    if similarity >= settings.claim_support_threshold:
        if grounding >= settings.claim_keyword_overlap_min:
            status = "supported"
            detail = (
                f"grounded in '{entry.title}' ({entry.source}) with {similarity:.2f} "
                f"semantic similarity and {grounding:.2f} keyword overlap"
                if entry
                else f"grounded with {similarity:.2f} similarity"
            )
        else:
            # Topically close but the specifics do not line up - the classic signature
            # of a fabricated detail inserted into a familiar-sounding sentence.
            status = "partially_supported"
            detail = (
                f"the corpus discusses this topic ('{entry.title}') at {similarity:.2f} "
                f"similarity, but only {grounding:.2f} of the claim's specific terms "
                f"appear in that evidence (need {settings.claim_keyword_overlap_min:.2f}), "
                "so the specific details are not confirmed"
                if entry
                else "topically close but specific terms are not confirmed"
            )
    elif similarity >= settings.claim_weak_threshold:
        status = "partially_supported"
        detail = (
            f"only weakly related to '{entry.title}' ({similarity:.2f} similarity, "
            f"below the {settings.claim_support_threshold:.2f} support threshold)"
            if entry
            else f"weak evidence only ({similarity:.2f} similarity)"
        )
    else:
        status = "unsupported"
        detail = (
            f"no entry in the local reference corpus covers this claim "
            f"(best match {similarity:.2f}, below {settings.claim_weak_threshold:.2f}). "
            "The corpus is incomplete, so this is unverifiable rather than false."
        )

    if use_entailment and status == "supported":
        # Words matched, but no corpus sentence about the claim's subject was close
        # enough to read, so nothing actually confirmed it.
        status = "partially_supported"
        detail = (
            f"shares vocabulary with '{entry.title}' ({similarity:.2f} similarity) but no "
            "corpus sentence about the same subject confirms it"
            if entry else "matched by vocabulary only; not confirmed"
        )

    return ClaimVerification(
        claim=claim,
        status=status,
        similarity=round(similarity, 4),
        keyword_grounding=round(grounding, 4),
        entry=entry,
        detail=detail,
    )


def verify_claims(
    claims: list[Claim],
    *,
    domain: str | None = None,
    extra_context: list[str] | None = None,
) -> list[ClaimVerification]:
    return [
        verify_claim(c, domain=domain, extra_context=extra_context) for c in claims
    ]


def to_evidence(results: list[ClaimVerification]) -> list[EvidenceItem]:
    return [
        EvidenceItem(
            claim=r.claim.text,
            supported=r.supported,
            status=r.status,  # type: ignore[arg-type]
            similarity=r.similarity,
            keyword_grounding=r.keyword_grounding,
            source_id=r.entry.id if r.entry else None,
            source_title=r.entry.title if r.entry else None,
            source_text=(r.entry.text[:400] if r.entry else None),
        )
        for r in results
    ]
