from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse


class NormalizationError(ValueError):
    """Raised when a JSON object is not importable as the expected item type."""


@dataclass(slots=True, frozen=True)
class NormalizedRepo:
    owner: str
    name: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


@dataclass(slots=True)
class NormalizedLabel:
    name: str
    color: str | None = None
    description: str | None = None
    is_default: bool | None = None
    url: str | None = None


@dataclass(slots=True)
class NormalizedComment:
    kind: str
    external_id: str | None = None
    parent_external_id: str | None = None
    sequence: int = 0
    author: str | None = None
    author_association: str | None = None
    body: str = ""
    body_text: str = ""
    state: str | None = None
    path: str | None = None
    diff_hunk: str | None = None
    commit_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    submitted_at: str | None = None
    published_at: str | None = None
    url: str | None = None
    reactions_count: int | None = None


@dataclass(slots=True)
class NormalizedReleaseAsset:
    name: str
    label: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    download_count: int | None = None
    state: str | None = None
    browser_download_url: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


@dataclass(slots=True)
class NormalizedItem:
    repo: NormalizedRepo | None
    kind: str
    item_key: str
    number: int | None = None
    tag_name: str | None = None
    title: str = ""
    body: str = ""
    body_text: str = ""
    state: str | None = None
    state_reason: str | None = None
    author: str | None = None
    author_association: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    closed_at: str | None = None
    published_at: str | None = None
    url: str | None = None
    comments_count: int | None = None
    reactions_count: int | None = None
    merged_at: str | None = None
    is_draft: bool | None = None
    base_ref: str | None = None
    head_ref: str | None = None
    merge_commit_sha: str | None = None
    is_prerelease: bool | None = None
    is_draft_release: bool | None = None
    target_commitish: str | None = None
    labels: list[str] = field(default_factory=list)
    comments: list[NormalizedComment] = field(default_factory=list)
    release_assets: list[NormalizedReleaseAsset] = field(default_factory=list)
    source_path: str = ""
    source_mtime: int | None = None
    source_size: int | None = None


@dataclass(slots=True)
class NormalizedAttachment:
    manifest_path: str
    local_path: str | None = None
    original_url: str | None = None
    original_filename: str | None = None
    saved_as: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    success: bool | None = None
    http_status: int | None = None
    downloaded_at: str | None = None
    error: str | None = None


@dataclass(slots=True)
class NormalizedAttachmentManifest:
    item_kind: str
    item_key: str
    manifest_path: str
    attachments: list[NormalizedAttachment]


def clean_text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def clean_optional_text(value: Any) -> str | None:
    return value if isinstance(value, str) and value != "" else None


def to_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def user_login(obj: Any) -> str | None:
    if isinstance(obj, dict):
        login = obj.get("login")
        return login if isinstance(login, str) and login else None
    return None


def reaction_count(data: dict[str, Any]) -> int | None:
    reactions = data.get("reactions")
    if isinstance(reactions, dict):
        return to_int(reactions.get("total_count"))
    groups = data.get("reactionGroups")
    if isinstance(groups, list):
        total = 0
        seen = False
        for group in groups:
            if not isinstance(group, dict):
                continue
            reactors = group.get("reactors")
            if isinstance(reactors, dict):
                count = to_int(reactors.get("totalCount"))
                if count is not None:
                    total += count
                    seen = True
        return total if seen else None
    return None


def _parts_from_url(value: str) -> list[str]:
    parsed = urlparse(value)
    path = parsed.path if parsed.scheme or parsed.netloc else value
    return [unquote(part) for part in path.split("/") if part]


def repo_from_api_url(url: str | None) -> tuple[str, str] | None:
    if not isinstance(url, str) or not url:
        return None
    parts = _parts_from_url(url)
    for index, part in enumerate(parts):
        if part == "repos" and len(parts) > index + 2:
            return parts[index + 1], parts[index + 2]
    return None


def repo_from_web_url(url: str | None) -> tuple[str, str] | None:
    if not isinstance(url, str) or not url:
        return None
    parts = _parts_from_url(url)
    if len(parts) >= 2 and parts[0] != "repos":
        return parts[0], parts[1]
    return None


def repo_from_full_name(value: Any) -> tuple[str, str] | None:
    if not isinstance(value, str) or "/" not in value:
        return None
    owner, repo = value.split("/", 1)
    if owner and repo:
        return owner, repo
    return None


def repo_from_any_url(url: str | None) -> tuple[str, str] | None:
    return repo_from_api_url(url) or repo_from_web_url(url)


def normalized_repo_from_tuple(value: tuple[str, str] | None) -> NormalizedRepo | None:
    if value is None:
        return None
    owner, repo = value
    return NormalizedRepo(owner=owner, name=repo)


def repo_from_issue(data: dict[str, Any]) -> NormalizedRepo | None:
    for key in ("repository_url", "html_url", "url", "comments_url"):
        repo = repo_from_any_url(data.get(key))
        if repo:
            return normalized_repo_from_tuple(repo)
    return None


def repo_from_pull(data: dict[str, Any]) -> NormalizedRepo | None:
    base = data.get("base")
    if isinstance(base, dict):
        base_repo = base.get("repo")
        if isinstance(base_repo, dict):
            repo = repo_from_full_name(base_repo.get("full_name"))
            if repo:
                return normalized_repo_from_tuple(repo)
    for key in ("html_url", "url", "issue_url"):
        repo = repo_from_any_url(data.get(key))
        if repo:
            return normalized_repo_from_tuple(repo)
    if isinstance(base, dict):
        base_repo = base.get("repo")
        if isinstance(base_repo, dict):
            repo = repo_from_any_url(base_repo.get("html_url"))
            if repo:
                return normalized_repo_from_tuple(repo)
    return None


def repo_from_discussion(data: dict[str, Any]) -> NormalizedRepo | None:
    for key in ("url", "resourcePath"):
        repo = repo_from_web_url(data.get(key))
        if repo:
            return normalized_repo_from_tuple(repo)
    for comment in data.get("comment_data") or []:
        if isinstance(comment, dict):
            for key in ("url", "resourcePath"):
                repo = repo_from_web_url(comment.get(key))
                if repo:
                    return normalized_repo_from_tuple(repo)
    return None


def repo_from_release(data: dict[str, Any]) -> NormalizedRepo | None:
    for key in ("html_url", "url", "assets_url", "tarball_url", "zipball_url"):
        repo = repo_from_any_url(data.get(key))
        if repo:
            return normalized_repo_from_tuple(repo)
    return None


def repo_from_label(data: dict[str, Any]) -> NormalizedRepo | None:
    return normalized_repo_from_tuple(repo_from_api_url(data.get("url")))


def normalize_label(data: dict[str, Any]) -> NormalizedLabel | None:
    name = clean_optional_text(data.get("name"))
    if not name:
        return None
    default_value = data.get("default")
    is_default = bool(default_value) if default_value is not None else None
    return NormalizedLabel(
        name=name,
        color=clean_optional_text(data.get("color")),
        description=clean_optional_text(data.get("description")),
        is_default=is_default,
        url=clean_optional_text(data.get("url")),
    )


def label_names(value: Any) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()

    if isinstance(value, list):
        iterable = value
    elif isinstance(value, dict):
        iterable = value.get("nodes") or []
    else:
        iterable = []

    for label in iterable:
        if isinstance(label, dict):
            name = clean_optional_text(label.get("name"))
            if name and name not in seen:
                names.append(name)
                seen.add(name)
    return names


def _external_id(data: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = data.get(key)
        if value is not None and value != "":
            return str(value)
    return None


def _comment_time(comment: NormalizedComment) -> str:
    return comment.created_at or comment.submitted_at or comment.published_at or comment.updated_at or ""


def _assign_sequences(comments: list[NormalizedComment]) -> list[NormalizedComment]:
    comments.sort(key=lambda comment: (_comment_time(comment), comment.kind, comment.external_id or ""))
    for index, comment in enumerate(comments, start=1):
        comment.sequence = index
    return comments


def _source_metadata(path: Path | None, backup_root: Path | None) -> tuple[str, int | None, int | None]:
    if path is None:
        return "", None, None
    try:
        source_path = str(path.relative_to(backup_root)) if backup_root else str(path)
    except ValueError:
        source_path = str(path)
    try:
        stat = path.stat()
    except OSError:
        return source_path, None, None
    return source_path, int(stat.st_mtime), int(stat.st_size)


def _number(data: dict[str, Any], kind: str) -> int:
    number = to_int(data.get("number"))
    if number is None:
        raise NormalizationError(f"Missing or invalid number for {kind}")
    return number


def normalize_issue(data: dict[str, Any], path: Path | None = None, backup_root: Path | None = None) -> NormalizedItem:
    number = _number(data, "issue")
    source_path, source_mtime, source_size = _source_metadata(path, backup_root)
    comments: list[NormalizedComment] = []
    for comment in data.get("comment_data") or []:
        if not isinstance(comment, dict):
            continue
        body = clean_text(comment.get("body"))
        comments.append(
            NormalizedComment(
                kind="issue_comment",
                external_id=_external_id(comment, "id", "node_id", "html_url", "url"),
                author=user_login(comment.get("user")),
                author_association=clean_optional_text(comment.get("author_association")),
                body=body,
                body_text=body,
                created_at=clean_optional_text(comment.get("created_at")),
                updated_at=clean_optional_text(comment.get("updated_at")),
                url=clean_optional_text(comment.get("html_url")) or clean_optional_text(comment.get("url")),
                reactions_count=reaction_count(comment),
            )
        )

    body = clean_text(data.get("body"))
    return NormalizedItem(
        repo=repo_from_issue(data),
        kind="issue",
        item_key=str(number),
        number=number,
        title=clean_text(data.get("title")),
        body=body,
        body_text=body,
        state=clean_optional_text(data.get("state")),
        state_reason=clean_optional_text(data.get("state_reason")),
        author=user_login(data.get("user")),
        author_association=clean_optional_text(data.get("author_association")),
        created_at=clean_optional_text(data.get("created_at")),
        updated_at=clean_optional_text(data.get("updated_at")),
        closed_at=clean_optional_text(data.get("closed_at")),
        url=clean_optional_text(data.get("html_url")) or clean_optional_text(data.get("url")),
        comments_count=to_int(data.get("comments")),
        reactions_count=reaction_count(data),
        labels=label_names(data.get("labels")),
        comments=_assign_sequences(comments),
        source_path=source_path,
        source_mtime=source_mtime,
        source_size=source_size,
    )


def normalize_pull(data: dict[str, Any], path: Path | None = None, backup_root: Path | None = None) -> NormalizedItem:
    number = _number(data, "pull request")
    source_path, source_mtime, source_size = _source_metadata(path, backup_root)
    comments: list[NormalizedComment] = []

    for comment in data.get("comment_regular_data") or []:
        if not isinstance(comment, dict):
            continue
        body = clean_text(comment.get("body"))
        comments.append(
            NormalizedComment(
                kind="pull_comment",
                external_id=_external_id(comment, "id", "node_id", "html_url", "url"),
                author=user_login(comment.get("user")),
                author_association=clean_optional_text(comment.get("author_association")),
                body=body,
                body_text=body,
                created_at=clean_optional_text(comment.get("created_at")),
                updated_at=clean_optional_text(comment.get("updated_at")),
                url=clean_optional_text(comment.get("html_url")) or clean_optional_text(comment.get("url")),
                reactions_count=reaction_count(comment),
            )
        )

    for comment in data.get("comment_data") or []:
        if not isinstance(comment, dict):
            continue
        body = clean_text(comment.get("body"))
        comments.append(
            NormalizedComment(
                kind="pull_review_comment",
                external_id=_external_id(comment, "id", "node_id", "html_url", "url"),
                author=user_login(comment.get("user")),
                author_association=clean_optional_text(comment.get("author_association")),
                body=body,
                body_text=body,
                path=clean_optional_text(comment.get("path")),
                diff_hunk=clean_optional_text(comment.get("diff_hunk")),
                commit_id=clean_optional_text(comment.get("commit_id")),
                created_at=clean_optional_text(comment.get("created_at")),
                updated_at=clean_optional_text(comment.get("updated_at")),
                url=clean_optional_text(comment.get("html_url")) or clean_optional_text(comment.get("url")),
                reactions_count=reaction_count(comment),
            )
        )

    for review in data.get("review_data") or []:
        if not isinstance(review, dict):
            continue
        body = clean_text(review.get("body"))
        comments.append(
            NormalizedComment(
                kind="pull_review",
                external_id=_external_id(review, "id", "node_id", "html_url", "url"),
                author=user_login(review.get("user")),
                author_association=clean_optional_text(review.get("author_association")),
                body=body,
                body_text=body,
                state=clean_optional_text(review.get("state")),
                commit_id=clean_optional_text(review.get("commit_id")),
                submitted_at=clean_optional_text(review.get("submitted_at")),
                url=clean_optional_text(review.get("html_url")) or clean_optional_text(review.get("pull_request_url")),
                reactions_count=reaction_count(review),
            )
        )

    base = data.get("base") if isinstance(data.get("base"), dict) else {}
    head = data.get("head") if isinstance(data.get("head"), dict) else {}
    body = clean_text(data.get("body"))
    return NormalizedItem(
        repo=repo_from_pull(data),
        kind="pull",
        item_key=str(number),
        number=number,
        title=clean_text(data.get("title")),
        body=body,
        body_text=body,
        state=clean_optional_text(data.get("state")),
        author=user_login(data.get("user")),
        author_association=clean_optional_text(data.get("author_association")),
        created_at=clean_optional_text(data.get("created_at")),
        updated_at=clean_optional_text(data.get("updated_at")),
        closed_at=clean_optional_text(data.get("closed_at")),
        url=clean_optional_text(data.get("html_url")) or clean_optional_text(data.get("url")),
        comments_count=to_int(data.get("comments")),
        reactions_count=reaction_count(data),
        merged_at=clean_optional_text(data.get("merged_at")),
        is_draft=bool(data.get("draft")),
        base_ref=clean_optional_text(base.get("ref")),
        head_ref=clean_optional_text(head.get("ref")),
        merge_commit_sha=clean_optional_text(data.get("merge_commit_sha")),
        labels=label_names(data.get("labels")),
        comments=_assign_sequences(comments),
        source_path=source_path,
        source_mtime=source_mtime,
        source_size=source_size,
    )


def normalize_discussion(data: dict[str, Any], path: Path | None = None, backup_root: Path | None = None) -> NormalizedItem:
    number = _number(data, "discussion")
    source_path, source_mtime, source_size = _source_metadata(path, backup_root)
    comments: list[NormalizedComment] = []

    for comment in data.get("comment_data") or []:
        if not isinstance(comment, dict):
            continue
        body = clean_text(comment.get("body")) or clean_text(comment.get("bodyText"))
        body_text = clean_text(comment.get("bodyText")) or body
        parent_id = _external_id(comment, "databaseId", "id", "url")
        comments.append(
            NormalizedComment(
                kind="discussion_comment",
                external_id=parent_id,
                author=user_login(comment.get("author")),
                author_association=clean_optional_text(comment.get("authorAssociation")),
                body=body,
                body_text=body_text,
                created_at=clean_optional_text(comment.get("createdAt")),
                updated_at=clean_optional_text(comment.get("updatedAt")),
                published_at=clean_optional_text(comment.get("publishedAt")),
                url=clean_optional_text(comment.get("url")),
                reactions_count=reaction_count(comment),
            )
        )
        for reply in comment.get("reply_data") or []:
            if not isinstance(reply, dict):
                continue
            reply_body = clean_text(reply.get("body")) or clean_text(reply.get("bodyText"))
            reply_body_text = clean_text(reply.get("bodyText")) or reply_body
            comments.append(
                NormalizedComment(
                    kind="discussion_reply",
                    external_id=_external_id(reply, "databaseId", "id", "url"),
                    parent_external_id=parent_id,
                    author=user_login(reply.get("author")),
                    author_association=clean_optional_text(reply.get("authorAssociation")),
                    body=reply_body,
                    body_text=reply_body_text,
                    created_at=clean_optional_text(reply.get("createdAt")),
                    updated_at=clean_optional_text(reply.get("updatedAt")),
                    published_at=clean_optional_text(reply.get("publishedAt")),
                    url=clean_optional_text(reply.get("url")),
                    reactions_count=reaction_count(reply),
                )
            )

    body = clean_text(data.get("body")) or clean_text(data.get("bodyText"))
    body_text = clean_text(data.get("bodyText")) or body
    state = "closed" if data.get("closed") else "open"
    return NormalizedItem(
        repo=repo_from_discussion(data),
        kind="discussion",
        item_key=str(number),
        number=number,
        title=clean_text(data.get("title")),
        body=body,
        body_text=body_text,
        state=state,
        state_reason=clean_optional_text(data.get("stateReason")),
        author=user_login(data.get("author")),
        author_association=clean_optional_text(data.get("authorAssociation")),
        created_at=clean_optional_text(data.get("createdAt")),
        updated_at=clean_optional_text(data.get("updatedAt")),
        closed_at=clean_optional_text(data.get("closedAt")),
        published_at=clean_optional_text(data.get("publishedAt")),
        url=clean_optional_text(data.get("url")),
        comments_count=to_int(data.get("comment_count")),
        reactions_count=reaction_count(data),
        labels=label_names(data.get("labels")),
        comments=_assign_sequences(comments),
        source_path=source_path,
        source_mtime=source_mtime,
        source_size=source_size,
    )


def normalize_release(data: dict[str, Any], path: Path | None = None, backup_root: Path | None = None) -> NormalizedItem:
    tag_name = clean_optional_text(data.get("tag_name")) or (path.stem if path else None)
    if not tag_name:
        raise NormalizationError("Missing release tag_name")
    source_path, source_mtime, source_size = _source_metadata(path, backup_root)
    assets: list[NormalizedReleaseAsset] = []
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = clean_optional_text(asset.get("name"))
        if not name:
            continue
        assets.append(
            NormalizedReleaseAsset(
                name=name,
                label=clean_optional_text(asset.get("label")),
                content_type=clean_optional_text(asset.get("content_type")),
                size_bytes=to_int(asset.get("size")),
                download_count=to_int(asset.get("download_count")),
                state=clean_optional_text(asset.get("state")),
                browser_download_url=clean_optional_text(asset.get("browser_download_url")),
                created_at=clean_optional_text(asset.get("created_at")),
                updated_at=clean_optional_text(asset.get("updated_at")),
            )
        )
    body = clean_text(data.get("body"))
    draft = bool(data.get("draft"))
    prerelease = bool(data.get("prerelease"))
    state = "draft" if draft else ("prerelease" if prerelease else "published")
    return NormalizedItem(
        repo=repo_from_release(data),
        kind="release",
        item_key=tag_name,
        tag_name=tag_name,
        title=clean_text(data.get("name")) or tag_name,
        body=body,
        body_text=body,
        state=state,
        author=user_login(data.get("author")),
        created_at=clean_optional_text(data.get("created_at")),
        updated_at=clean_optional_text(data.get("updated_at")),
        published_at=clean_optional_text(data.get("published_at")),
        url=clean_optional_text(data.get("html_url")) or clean_optional_text(data.get("url")),
        is_prerelease=prerelease,
        is_draft_release=draft,
        target_commitish=clean_optional_text(data.get("target_commitish")),
        release_assets=assets,
        source_path=source_path,
        source_mtime=source_mtime,
        source_size=source_size,
    )


def normalize_item(kind: str, data: dict[str, Any], path: Path | None = None, backup_root: Path | None = None) -> NormalizedItem:
    if kind == "issue":
        return normalize_issue(data, path, backup_root)
    if kind == "pull":
        return normalize_pull(data, path, backup_root)
    if kind == "discussion":
        return normalize_discussion(data, path, backup_root)
    if kind == "release":
        return normalize_release(data, path, backup_root)
    raise NormalizationError(f"Unsupported item kind: {kind}")


def discover_repo_from_item(kind: str, data: dict[str, Any]) -> NormalizedRepo | None:
    if kind == "issue":
        return repo_from_issue(data)
    if kind == "pull":
        return repo_from_pull(data)
    if kind == "discussion":
        return repo_from_discussion(data)
    if kind == "release":
        return repo_from_release(data)
    return None


def normalize_attachment_manifest(
    data: dict[str, Any],
    path: Path,
    backup_root: Path | None = None,
) -> NormalizedAttachmentManifest:
    parts = path.parts
    item_kind: str | None = None
    for index, part in enumerate(parts):
        if part == "attachments" and index > 0:
            parent = parts[index - 1]
            item_kind = {"issues": "issue", "pulls": "pull", "discussions": "discussion"}.get(parent)
            break
    if item_kind is None:
        manifest_type = data.get("item_type") or data.get("issue_type")
        if manifest_type in {"issue", "pull", "discussion"}:
            item_kind = str(manifest_type)
    if item_kind is None:
        raise NormalizationError(f"Could not determine item type for attachment manifest {path}")

    item_number = to_int(data.get("item_number")) or to_int(data.get("issue_number")) or to_int(path.parent.name)
    if item_number is None:
        raise NormalizationError(f"Could not determine item number for attachment manifest {path}")

    try:
        manifest_path = str(path.relative_to(backup_root)) if backup_root else str(path)
    except ValueError:
        manifest_path = str(path)

    attachments: list[NormalizedAttachment] = []
    for attachment in data.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        saved_as = clean_optional_text(attachment.get("saved_as"))
        local_path: str | None = None
        if saved_as:
            saved_path = path.parent / saved_as
            try:
                local_path = str(saved_path.relative_to(backup_root)) if backup_root else str(saved_path)
            except ValueError:
                local_path = str(saved_path)
        success_value = attachment.get("success")
        attachments.append(
            NormalizedAttachment(
                manifest_path=manifest_path,
                local_path=local_path,
                original_url=clean_optional_text(attachment.get("url")),
                original_filename=clean_optional_text(attachment.get("original_filename")),
                saved_as=saved_as,
                content_type=clean_optional_text(attachment.get("content_type")),
                size_bytes=to_int(attachment.get("size_bytes")),
                success=bool(success_value) if success_value is not None else None,
                http_status=to_int(attachment.get("http_status")),
                downloaded_at=clean_optional_text(attachment.get("downloaded_at")),
                error=clean_optional_text(attachment.get("error")),
            )
        )

    return NormalizedAttachmentManifest(
        item_kind=item_kind,
        item_key=str(item_number),
        manifest_path=manifest_path,
        attachments=attachments,
    )
