"""What the analysis meets on the way and keeps for the report of the editor (`candidates.json`).

A file that cannot be read or decoded is skipped and logged; here the same facts are also kept as data, so the editor
can say which files were left out and why. Every stage appends to one `AnalysisLog` (the stages run one after the other).
"""

from dataclasses import dataclass, field

METADATA_UNREADABLE = "metadata_unreadable"  # the file gave no usable metadata: it is not analyzed at all
SAMPLING_FAILED = "sampling_failed"  # the metadata is fine but the frames could not be decoded: no candidates


@dataclass(frozen=True)
class Issue:
    path: str  # relative to the input folder
    code: str
    message: str  # what the tool said, for the details line of the report

    def to_dict(self) -> dict:
        return {"path": self.path, "code": self.code, "message": self.message}


@dataclass
class AnalysisLog:
    issues: list[Issue] = field(default_factory=list)
    metadata_cached: set[str] = field(default_factory=set)  # paths whose metadata was already in the cache
    technical_cached: set[str] = field(default_factory=set)  # paths whose candidates were already in the cache

    def issue(self, media, code: str, error: Exception) -> None:
        """Keep a failure of `media` (a `MediaFile`): the report names the file by its relative path, never the folder."""
        self.issues.append(Issue(media.rel_path.as_posix(), code, str(error).replace(str(media.path), media.rel_path.as_posix())))
