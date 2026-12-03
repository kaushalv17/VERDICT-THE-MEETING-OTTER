"""Exact transcript citation validation; semantic support is a separate review."""
from dataclasses import dataclass


@dataclass(frozen=True)
class LineRevision:
    line_id: str
    revision: int
    text: str
    start_ms: int
    end_ms: int
    channel: int | None = None
    speaker: str | None = None


@dataclass(frozen=True)
class Citation:
    line_id: str
    revision: int
    start_char: int
    end_char: int
    quote: str


def validate_citation(line: LineRevision, citation: Citation) -> bool:
    """Exact offsets are into the immutable Python Unicode string revision.

    A matching citation proves provenance only. Callers must separately record
    semantic and human review states; neither can be inferred here.
    """
    return (line.line_id == citation.line_id and line.revision == citation.revision
            and 0 <= citation.start_char < citation.end_char <= len(line.text)
            and line.text[citation.start_char:citation.end_char] == citation.quote)
