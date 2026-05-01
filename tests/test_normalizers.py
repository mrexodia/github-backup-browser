from pathlib import Path

import pytest

from ghbb.normalizers import (
    normalize_attachment_manifest,
    normalize_discussion,
    normalize_issue,
    normalize_pull,
    normalize_release,
)

SAMPLE_ROOT = Path("C:/CodeBlocks/ggml-org-backup/backup")


def test_normalize_minimal_issue() -> None:
    item = normalize_issue(
        {
            "repository_url": "https://api.github.com/repos/ggml-org/ggml",
            "number": 1,
            "title": "Issue title",
            "body": "Fabrice Bellard",
            "state": "closed",
            "user": {"login": "author"},
            "labels": [{"name": "question"}],
            "comment_data": [{"id": 10, "body": "comment", "user": {"login": "commenter"}}],
        }
    )
    assert item.repo and item.repo.full_name == "ggml-org/ggml"
    assert item.kind == "issue"
    assert item.item_key == "1"
    assert item.labels == ["question"]
    assert item.comments[0].kind == "issue_comment"


def test_attachment_manifest_maps_parent_and_paths(tmp_path: Path) -> None:
    manifest_path = tmp_path / "backup" / "repositories" / "ggml" / "issues" / "attachments" / "1010" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    data = {
        "item_number": 1010,
        "attachments": [
            {
                "url": "https://github.com/user-attachments/assets/abc",
                "success": True,
                "http_status": 200,
                "content_type": "image/png",
                "original_filename": "image.png",
                "size_bytes": 123,
                "saved_as": "abc.png",
            }
        ],
    }
    manifest = normalize_attachment_manifest(data, manifest_path, tmp_path / "backup")
    assert manifest.item_kind == "issue"
    assert manifest.item_key == "1010"
    assert manifest.attachments[0].local_path.endswith("abc.png")


@pytest.mark.skipif(not SAMPLE_ROOT.exists(), reason="local ggml backup sample is not available")
def test_normalize_local_backup_samples() -> None:
    import json

    issue_path = SAMPLE_ROOT / "repositories" / "ggml" / "issues" / "1.json"
    pull_path = SAMPLE_ROOT / "repositories" / "llama.cpp" / "pulls" / "10001.json"
    discussion_path = SAMPLE_ROOT / "repositories" / "ggml" / "discussions" / "32.json"
    release_path = SAMPLE_ROOT / "repositories" / "llama.cpp" / "releases" / "b1046.json"

    issue = normalize_issue(json.loads(issue_path.read_text(encoding="utf-8")), issue_path, SAMPLE_ROOT)
    pull = normalize_pull(json.loads(pull_path.read_text(encoding="utf-8")), pull_path, SAMPLE_ROOT)
    discussion = normalize_discussion(json.loads(discussion_path.read_text(encoding="utf-8")), discussion_path, SAMPLE_ROOT)
    release = normalize_release(json.loads(release_path.read_text(encoding="utf-8")), release_path, SAMPLE_ROOT)

    assert issue.repo and issue.repo.full_name == "ggml-org/ggml"
    assert issue.number == 1 and issue.comments
    assert pull.repo and pull.repo.full_name == "ggml-org/llama.cpp"
    assert pull.number == 10001 and pull.comments
    assert discussion.repo and discussion.repo.full_name == "ggml-org/ggml"
    assert discussion.number == 32
    assert release.repo and release.repo.full_name == "ggml-org/llama.cpp"
    assert release.item_key == "b1046" and release.release_assets
