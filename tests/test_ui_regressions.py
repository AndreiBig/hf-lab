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
