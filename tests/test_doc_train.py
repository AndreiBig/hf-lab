"""Exemple de antrenare din documente și comparația original / antrenat."""
import json

import pytest

from hflab import doc_train, face_run, hud, lora, quality, rag, studio, usage, versus

TEXT = "Garanția produsului Aurora X este de 24 de luni de la data cumpărării și se acordă doar cu factura. " * 4
REPLY = """1. **Întrebare:** Cât este garanția produsului Aurora X?
**Răspuns:** Garanția este de 24 de luni.

2. **Întrebare:** Ce trebuie prezentat pentru garanția Aurora X?
**Răspuns:** Trebuie prezentată factura."""


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(doc_train, "STORE", tmp_path / "date" / "propuneri.json")
    monkeypatch.setattr(doc_train, "OUTPUT", tmp_path / "date" / "din_documente.jsonl")
    monkeypatch.setattr(rag, "KB_DIR", tmp_path / "documente")
    monkeypatch.setattr(doc_train, "MODEL", {"task": "text-generation", "kind": "gguf"})
    monkeypatch.setattr(face_run, "_busy", lambda: "")
    folder = tmp_path / "documente" / "baza"
    folder.mkdir(parents=True)
    (folder / "meta.json").write_text("{}")
    chunks = [{"doc": "a.txt", "page": None, "text": TEXT}, {"doc": "b.txt", "page": 2, "text": TEXT}]
    (folder / "chunks.jsonl").write_text("".join(json.dumps(c) + "\n" for c in chunks))


def test_parse_ignores_vague_and_incomplete_pairs():
    assert doc_train.parse(REPLY) == [("Cât este garanția produsului Aurora X?", "Garanția este de 24 de luni."),
                                      ("Ce trebuie prezentat pentru garanția Aurora X?", "Trebuie prezentată factura.")]
    assert doc_train.parse("Întrebare: Ce spune textul de mai sus?\nRăspuns: Multe.") == []
    assert doc_train.parse("Întrebare: Cine plătește transportul?") == []
    assert doc_train.parse("<think>Întrebare: x</think>Question: Who pays the cost?\nAnswer: The buyer.") == [
        ("Who pays the cost?", "The buyer.")]


def test_support_flags_invented_numbers():
    assert doc_train.support("Garanția este de 24 de luni.", TEXT) == "bun"
    assert doc_train.support("Garanția este de 36 de luni.", TEXT) == "slab"
    assert doc_train.support("Transportul durează foarte puțin.", TEXT) == "slab"


def test_only_approved_examples_reach_training(monkeypatch):
    prompts = []

    def stream(messages, *args, **kwargs):
        prompts.append(messages[0]["content"])
        yield REPLY, 10, 0.1
    monkeypatch.setattr(doc_train._engine, "stream_generate", stream)
    assert "2 exemple noi" in list(doc_train.generate("baza", "a.txt", 10, 2))[-1]
    assert len(prompts) == 1 and "a.txt" in prompts[0]  # doar documentul ales
    assert "Niciun exemplu nou" in list(doc_train.generate("baza", None, 10, 2))[-1]  # duplicatele nu se adaugă
    assert not doc_train.OUTPUT.exists() and not doc_train.RUN["running"]

    table = doc_train.rows()[::-1]  # tabel sortat altfel în pagină
    table[0][0], table[0][3] = True, "Este nevoie de factură."
    assert "1 aprobate" in doc_train.keep(table)
    lines = [json.loads(x) for x in doc_train.OUTPUT.read_text().splitlines()]
    assert [x["messages"][1]["content"] for x in lines] == ["Este nevoie de factură."]
    assert lora.count(doc_train.OUTPUT) == 1
    assert doc_train.drop(doc_train.rows()) == 1 and doc_train.rows() == []
    back = doc_train.rows("approved")
    back[0][0] = False
    doc_train.keep(back)
    assert not doc_train.OUTPUT.exists() and len(doc_train.rows()) == 1


def test_generation_refuses_without_model_or_when_busy(monkeypatch):
    assert "Alege întâi" in list(doc_train.generate(None, None, 5, 2))[-1]
    monkeypatch.setattr(face_run, "_busy", lambda: "rulează o antrenare")
    assert "rulează o antrenare" in list(doc_train.generate("baza", None, 5, 2))[-1]
    doc_train.MODEL["task"] = None
    assert "Încarcă întâi" in list(doc_train.generate("baza", None, 5, 2))[-1]


def test_stop_and_activity(monkeypatch):
    def stream(*args, **kwargs):
        assert any(a[0] == "documente" for a in hud.activities())
        doc_train.stop()
        yield REPLY, 10, 0.1
    monkeypatch.setattr(doc_train._engine, "stream_generate", stream)
    last = list(doc_train.generate("baza", None, 10, 2))[-1]
    assert "(oprit)" in last and len(doc_train.rows()) == 2  # ce s-a scris până la oprire rămâne


def test_versus_measures_learning_and_memory(tmp_path, monkeypatch):
    models = tmp_path / "models"
    (models / "Baza").mkdir(parents=True)
    (models / "Baza-LoRA-x").mkdir()
    job = tmp_path / "job"
    job.mkdir()
    data = tmp_path / "date.jsonl"
    data.write_text(json.dumps({"messages": [{"role": "user", "content": "q"}, {"role": "assistant", "content": "roșu și verde"}]}) + "\n")
    (job / "job.json").write_text(json.dumps({"data": [str(data)]}))
    (models / "Baza-LoRA-x" / "HFLAB_LORA.json").write_text(json.dumps({"base": str(models / "Baza"), "job": str(job), "name": "x"}))
    monkeypatch.setattr(versus, "MODELS_DIR", models)
    now, unloaded = {"task": None}, []

    def load(name, *args, **kwargs):
        now.update(task="text-generation", name=name)
        return ["ok"]
    monkeypatch.setattr(versus, "MODEL", now)
    monkeypatch.setattr(versus._engine, "on_pick_local", lambda name: "auto")
    monkeypatch.setattr(versus._engine, "load_model", load)
    monkeypatch.setattr(versus._engine, "unload_model", lambda: unloaded.append(now["name"]))
    monkeypatch.setattr(versus._engine, "stream_generate",
                        lambda *a, **k: iter([("roșu și verde" if "LoRA" in now["name"] else "nu știu", 3, 0.1)]))
    monkeypatch.setattr(quality, "run_quality_current", lambda: ({"scor": "50%" if "LoRA" in now["name"] else "80%", "data": "azi"}, []))
    monkeypatch.setattr(quality, "quality_rows", lambda: [])
    assert versus.choices()[0][1] == "Baza-LoRA-x" and "nu a fost încă" in versus.card("Baza-LoRA-x")
    final = list(versus.run("Baza-LoRA-x", "auto", 0, 0, 0, None))[-1]
    assert unloaded == ["Baza", "Baza-LoRA-x"] and "100%" in final[0]
    assert "A învățat din exemplele tale." in final[0] and "A pierdut 6" in final[0]
    assert "100%" in versus.card("Baza-LoRA-x")  # rămâne salvat


def test_unsloth_speed_is_remembered(monkeypatch):
    monkeypatch.setattr(usage, "MODEL", {"kind": "openai", "obj": {"url": studio.url()}, "owned": None})
    assert usage.face() == "unsloth"
