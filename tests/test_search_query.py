from ghbb.search import build_fts_query, normalize_kind


def test_fts_query_builder_words_and_phrases() -> None:
    assert build_fts_query("KV cache") == '"KV" "cache"'
    assert build_fts_query('"Fabrice Bellard"') == '"Fabrice Bellard"'


def test_fts_query_builder_code_identifiers() -> None:
    assert build_fts_query("ggml_backend_cuda") == '"ggml_backend_cuda"'
    assert build_fts_query("C++ #include src/foo.cpp") == '"C++" "#include" "src/foo.cpp"'


def test_kind_aliases() -> None:
    assert normalize_kind("pr") == "pull"
    assert normalize_kind("issues") == "issue"
    assert normalize_kind("releases") == "release"
