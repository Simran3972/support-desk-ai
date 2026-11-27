import hashlib

from app.services.policy_documents import chunk_policy_document, load_policy_document


def _write_policy(tmp_path, text):
    path = tmp_path / "return_policy.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_markdown_loading_records_source_and_content_hash(tmp_path):
    text = "# Returns\n\nOverview text.\n\n## Books\nBooks can be returned."
    document = load_policy_document(_write_policy(tmp_path, text))

    assert document.source == "return_policy.md"
    assert document.text == text
    assert document.content_hash == hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_empty_document_produces_no_chunks(tmp_path):
    document = load_policy_document(_write_policy(tmp_path, " \n"))

    assert chunk_policy_document(document) == []


def test_chunks_preserve_section_metadata_and_document_version(tmp_path):
    document = load_policy_document(_write_policy(
        tmp_path,
        "# Return Policy\n\nIntroductory note.\n\n## Books\nBooks are refundable for ten days.",
    ))

    chunks = chunk_policy_document(document)

    assert [chunk.section_title for chunk in chunks] == ["Overview", "Books"]
    assert all(chunk.source == "return_policy.md" for chunk in chunks)
    assert all(chunk.document_hash == document.content_hash for chunk in chunks)
    assert chunks[1].metadata()["chunk_index"] == 0
    assert chunks[1].metadata()["content_hash"] == chunks[1].content_hash
    assert chunks[1].text.startswith("Section: Books\n\n")


def test_long_sections_split_on_sentence_boundaries_with_overlap(tmp_path):
    sentences = [
        f"Rule {index} explains a distinct return condition for customers and preserves the full policy meaning."
        for index in range(18)
    ]
    document = load_policy_document(_write_policy(tmp_path, "## General\n" + " ".join(sentences)))

    chunks = chunk_policy_document(document, chunk_size=240, chunk_overlap=55)

    assert len(chunks) > 2
    assert all(len(chunk.text) <= 240 for chunk in chunks)
    previous_words = chunks[0].text.split()
    next_words = chunks[1].text.split()
    assert any(" ".join(previous_words[-count:]) in " ".join(next_words) for count in range(2, 6))


def test_chunk_ids_are_stable_for_same_content_and_change_with_content(tmp_path):
    path = _write_policy(tmp_path, "## General\nRefunds are allowed within seven days.")
    first = chunk_policy_document(load_policy_document(path))
    repeated = chunk_policy_document(load_policy_document(path))
    path.write_text("## General\nRefunds are allowed within eight days.", encoding="utf-8")
    updated = chunk_policy_document(load_policy_document(path))

    assert [chunk.id for chunk in first] == [chunk.id for chunk in repeated]
    assert first[0].id != updated[0].id
