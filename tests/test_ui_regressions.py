import gradio as gr
import pytest

from hflab import chat, compare, servers


def test_confirm_exact_uninstall_per_session(monkeypatch):
    manager = servers.app_manager
    monkeypatch.setattr(manager, "find", lambda k: True)
    stops = []
    monkeypatch.setattr(manager, "stop", stops.append)
    monkeypatch.setattr(manager, "run_queue", lambda jobs: "confirmed")
    first, second = {}, {}

    def press(session, purge):
        return servers.mgr_action("uninstall", ["ollama"], None, purge, session=session)

    assert "Sigur" in press(first, False)
    assert "Sigur" in press(first, True)
    assert "Sigur" in press(second, True)
    assert not stops
    assert press(first, True) == "confirmed"
    assert stops == ["ollama"]
    assert "Sigur" in press(first, True)


def test_archive_delete_only_resets_active(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "CHATS_DIR", tmp_path)
    history = [{"role": "user", "content": "Salut"}]
    one, two = [chat.save_chat(None, history, "") for _ in range(2)]
    assert chat.delete_from_archive(two, one)[4] == one
    assert chat.chat_open(one)[0] == history
    assert chat.delete_from_archive(one, one)[2:5] == ([], [], None)
    with pytest.raises(gr.Error):
        chat.chat_open(one)


def test_image_only_preserved_on_text_backend(monkeypatch):
    monkeypatch.setitem(chat.MODEL, "kind", "transformers")
    monkeypatch.setitem(chat.MODEL, "task", "text-generation")
    msg = {"text": None, "files": ["example.png"]}
    frames = list(chat.chat_fn(msg, [], [], None, "", 10, .5, .9))
    assert len(frames) == 1 and frames[0][1] == msg
    assert "suport vizual" in frames[0][2]


def test_comparison_selection_and_incomplete_vote(tmp_path, monkeypatch):
    monkeypatch.setattr(compare, "CMP_VOTES", tmp_path / "votes")
    for side in "AB":
        monkeypatch.setitem(compare.CMP, side, {"name": side, "selection": side})
    with pytest.raises(gr.Error, match="Selecția"):
        list(compare.cmp_run("test", [], [], "", 16, .5, "A", "other"))
    h = [{"role": "user", "content": "test"}, {"role": "assistant", "content": "ok"}]
    with pytest.raises(gr.Error):
        compare.cmp_vote("A", h, h[:-1])
    assert not compare.CMP_VOTES.exists()
    assert "Scor" in compare.cmp_vote("B", h, h)


def test_confirmation_session_expiration_and_consumption(monkeypatch):
    from hflab import confirmation
    first, second = {}, {}
    monkeypatch.setattr(confirmation, "monotonic", lambda: 10)
    assert not confirmation.confirmed(first, "one")
    assert not confirmation.confirmed(second, "one")
    assert not confirmation.confirmed(first, "other")
    assert confirmation.confirmed(first, "other")
    assert not confirmation.confirmed(first, "other")
    monkeypatch.setattr(confirmation, "monotonic", lambda: 26)
    assert not confirmation.confirmed(second, "one")


def test_kb_deletion_session(tmp_path, monkeypatch):
    from hflab import rag
    monkeypatch.setattr(rag, "KB_DIR", tmp_path)
    monkeypatch.setattr(rag.Embedder, "best", staticmethod(lambda: rag.Embedder("test:fake")))
    rag.ui_create("Test")
    session = {}
    assert "din nou" in rag.ui_delete_kb("Test", session)[-2]
    assert "din nou" in rag.ui_delete_kb("Test", {})[-2]
    assert rag.kb_list() == ["Test"]
    assert rag.ui_delete_kb("Test", session)[-1] == []
    assert not rag.kb_list()


def test_dialog_selection_and_running_guard(monkeypatch):
    from hflab import dialog
    monkeypatch.setattr(dialog, "PART", {s: {"selection": s} for s in "AB"})
    dialog.check_selection("A", "B")
    with pytest.raises(gr.Error):
        dialog.check_selection("A", "C")
    monkeypatch.setitem(dialog.RUN, "running", True)
    with pytest.raises(gr.Error):
        dialog.unload_models()
    with pytest.raises(gr.Error):
        dialog.load_models("A", "B")


def test_training_drops_malformed_conversations(tmp_path, monkeypatch):
    import json
    from hflab import lora
    monkeypatch.setattr(lora, "DATA_DIR", tmp_path)
    source = tmp_path / "input.jsonl"
    messages = [{"role": "user", "content": "Test"},
                {"role": "assistant", "content": "Acesta este un răspuns complet."}]
    rows = [messages, messages, [{"role": "assistant", "content": [1]}],
            [{"content": "fără rol"}, messages[-1]]]
    source.write_text("".join(json.dumps({"messages": row}) + "\n" for row in rows))
    result, report = lora.clean_data([source])
    assert lora.count(result) == 1
    assert "2 invalide" in report


def test_training_selection_is_consumed_and_uses_current_parameters(monkeypatch):
    from hflab import lora, lora_ui

    monkeypatch.setattr(lora, "base_choices", lambda: [("Model", "model")])
    monkeypatch.setattr(lora, "default_base", lambda choices: "model")
    monkeypatch.setattr(lora, "data_choices", lambda: [("Dialog", "dialog"), ("Manual", "manual")])
    monkeypatch.setattr(lora, "preview", lambda files: "")
    monkeypatch.setattr(lora, "estimate", lambda *args: args)
    with gr.Blocks(analytics_enabled=False):
        selection = gr.State(None)
        open_tab, inputs, outputs = lora_ui.build(selection)
        assert inputs[4] is selection and outputs[-1] is selection
        first = open_tab("model", ["manual"], None, "peft", "dialog", 1536, 3)
        second = open_tab("model", ["manual"], None, "peft", None, 512, 1)
    assert first[1]["value"] == ["dialog"] and first[-1] is None
    assert first[3] == ("model", 1536, 3, "peft")
    assert second[1]["value"] == ["manual"]
    assert second[3] == ("model", 512, 1, "peft")


def test_training_rejects_missing_or_inaccessible_jobs(tmp_path, monkeypatch):
    from hflab import lora
    monkeypatch.setattr(lora, "JOBS_DIR", tmp_path)
    folder = tmp_path / "example"
    folder.mkdir()
    with pytest.raises(gr.Error):
        lora.delete_job(str(folder))
    config = folder / "job.json"
    config.write_text('{"name":')
    assert lora.job_choices() == []
    config.write_text('{"name":"test","base":"model"}')
    assert lora.job_choices()[0][1] == str(folder)

    def blocked(path):
        raise PermissionError

    with monkeypatch.context() as scoped:
        scoped.setattr(lora.shutil, "rmtree", blocked)
        with pytest.raises(gr.Error, match="permisiunile"):
            lora.delete_job(str(folder))
    assert folder.exists()
    lora.delete_job(str(folder))
    assert not folder.exists()
