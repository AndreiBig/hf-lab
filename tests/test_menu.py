"""Meniul: 10 taburi, fiecare secțiune la locul ei, nicio legătură spre un tab sau panou care nu mai există."""
import re
from pathlib import Path

import gradio as gr
import pytest

from hflab import dialog_ui, interfaces, lora_ui, ui

WEB = Path(ui.hud.WEB)
IDS = [key for key, _ in ui.MENU]


@pytest.fixture(scope="module")
def blocks():
    return list(ui.build_ui().blocks.values())


def home(block):
    while block is not None and not isinstance(block, gr.Tab):
        if "labView" in (getattr(block, "elem_classes", None) or []):
            return block.elem_id.removeprefix("view-")
        block = block.parent
    return block.id if block else None


def test_menu_order_and_sections(blocks):
    assert [b.id for b in blocks if isinstance(b, gr.Tab)] == IDS and len(IDS) == 10
    where = {b.elem_id: home(b) for b in blocks if getattr(b, "elem_id", None)}
    expected = {"prefsPane": "settings", "lookPane": "settings", "accountPane": "settings", "systemPane": "settings",
                "accessDesk": "settings", "stationDetails": "settings", "memoryPanel": "settings", "backupPanel": "settings",
                "comparePane": "teste", "benchPane": "teste", "pairLab": "teste", "raceLive": "teste",
                "faces": "interfete", "nodes": "interfete", "nodeAdmin": "interfete", "nodeConfig": "interfete",
                "flight": None, "library": "modele", "composer": "testare", "trainStudio": "antrenare", "dialogStudio": "dialog"}
    for elem, tab in expected.items():
        assert tab is None or where[elem] == tab, elem


def test_destinations_mount_before_first_selection(blocks):
    # The tab strip routes requests. Putting the controls back inside gr.Tab
    # would defer construction of the whole page to the user's first click.
    panels = [b for b in blocks if "labView" in (getattr(b, "elem_classes", None) or [])]
    assert [b.elem_id for b in panels] == [f"view-{key}" for key in IDS if key != "dashboard"]
    assert all(b.children and b.parent.elem_id == "sections" for b in panels)
    assert all(not b.children for b in blocks if isinstance(b, gr.Tab) and b.id != "dashboard")


def test_every_link_leads_somewhere(blocks):
    panes = {b.elem_id for b in blocks if str(getattr(b, "elem_id", "")).endswith("Pane")}
    source = Path(ui.__file__).read_text()
    assert set(re.findall(r'selected="(\w+)"', source)) <= set(IDS)
    assert set(re.findall(r"hfPane\('(\w+)'\)", source)) <= panes
    script = (WEB / "experience.js").read_text()
    places = re.findall(r"(\w+):\['(\w+)',(?:'(\w+)'|null),'[^']+'\]", script)
    assert {p[0] for p in places} == {"cont", "sistem", "themes", "servere", "compara", "benchmark"}
    assert {p[1] for p in places} <= set(IDS) and {p[2] for p in places if p[2]} <= panes
    assert set(re.findall(r"tabId(?:!==|===)'(\w+)'", script)) <= set(IDS)


def test_every_tab_has_an_icon():
    glyphs = re.search(r"glyphs=\{(.*?)\}", (WEB / "lab.js").read_text())[1]
    named = {t for t, title in ui.MENU if title in dialog_ui.ICON_JS + lora_ui.ICON_JS}
    assert set(re.findall(r"(\w+):", glyphs)) | named == set(IDS)


def test_rare_actions_sit_under_more(monkeypatch):
    monkeypatch.setattr(interfaces.face_run, "tip_row", lambda key: "<i>sfat</i>")
    monkeypatch.setattr(interfaces.face_setup, "extras", lambda key: '<button data-op="remove">x</button>')
    monkeypatch.setattr(interfaces.face_setup, "button", lambda key: '<button data-op="install">y</button>')
    card = interfaces._card("ollama", "", 1)
    before, fold = card.split('<details class="faceFold">')
    assert "sfat" in fold and 'data-op="remove"' in fold and 'data-op="install"' in before
    monkeypatch.setattr(interfaces.face_run, "tip_row", lambda key: "")
    monkeypatch.setattr(interfaces.face_setup, "extras", lambda key: "")
    assert "<details" not in interfaces._card("ollama", "", 1)


def test_menu_sections_start_at_existing_tabs():
    groups = re.findall(r"(\w+):'([^']+)'", re.search(r"groups=\{(.*?)\}", (WEB / "lab.js").read_text())[1])
    assert [title for _, title in groups] == ["Modele", "Chat AI", "Train AI", "Sistem"]
    starts = [IDS.index(key) for key, _ in groups]
    sections = [IDS[a:b] for a, b in zip([0, *starts], [*starts, None])]
    assert sections == [["dashboard"], ["cauta", "modele", "teste", "interfete"], ["testare"],
                        ["dialog", "documente", "antrenare"], ["settings"]]
