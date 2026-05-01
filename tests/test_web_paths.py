from ghbb.web import local_item_path


def test_local_item_path_mirrors_github_item_urls() -> None:
    assert local_item_path({"owner": "ggml-org", "repo_name": "ggml", "kind": "discussion", "item_key": "1430"}) == "/ggml-org/ggml/discussions/1430"
    assert local_item_path({"owner": "ggml-org", "repo_name": "ggml", "kind": "pull", "item_key": "1457"}) == "/ggml-org/ggml/pull/1457"
    assert local_item_path({"owner": "ggml-org", "repo_name": "ggml", "kind": "issue", "item_key": "1447"}) == "/ggml-org/ggml/issues/1447"
    assert local_item_path({"repo": "ggml-org/llama.cpp", "kind": "release", "item_key": "b1046"}) == "/ggml-org/llama.cpp/releases/tag/b1046"
