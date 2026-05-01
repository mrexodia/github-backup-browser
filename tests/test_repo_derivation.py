from ghbb.normalizers import repo_from_api_url, repo_from_web_url


def test_repo_from_api_url() -> None:
    assert repo_from_api_url("https://api.github.com/repos/ggml-org/ggml/issues/1") == ("ggml-org", "ggml")
    assert repo_from_api_url("https://github.example.test/api/v3/repos/acme/widgets/issues/1") == ("acme", "widgets")


def test_repo_from_web_url() -> None:
    assert repo_from_web_url("https://github.com/ggml-org/llama.cpp/discussions/32") == ("ggml-org", "llama.cpp")
    assert repo_from_web_url("/ggml-org/ggml/discussions/32") == ("ggml-org", "ggml")
