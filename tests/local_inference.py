"""Run manually with PYTHONPATH=. .venv/bin/python tests/local_inference.py"""
import os
import tempfile
from pathlib import Path
os.environ["HF_HUB_OFFLINE"] = "1"
from hflab import engine, chat, local, tools

def check(name):
    if local.missing_weights(engine.MODELS_DIR / name):
        print("INCOMPLET", name)
        return
    task = engine.on_pick_local(name)
    print(name, task)
    status = engine.load_model(name, task, "cpu", 0, 6, 1024)[0]
    print(status)
    assert engine.MODEL["kind"], status
    if task == "text-generation":
        history, _, stats, api, key = list(chat.chat_fn("What is 2 + 2?", [], [], None, "", 24, 0.1, 0.9))[-1]
        print(stats, api[-1]["content"])
        assert key and chat.chat_open(key)[1] == api
        assert list(chat.regenerate(history, api, "", 24, 0.1, 0.9))[-1][-1] not in (None, key)
        import gradio as gr
        box = gr.Chatbot()
        returned = box.preprocess(box.postprocess(history))
        second = list(chat.chat_fn("And 3 + 3?", returned, api, key, "", 24, .1, .9))[-1]
        assert len(chat.chat_open(key)[1]) == 4, second[2]
        assert chat.chat_export(key, history, "")[0]["value"]
    elif task == "text-to-image":
        images, stats = engine.generate_image("a red sailboat on a mountain lake at sunrise", "", 2, 0, 512, 512, 7860, 1)
        print(stats)
        assert images and images[0].size == (512,512)
        path = next((engine.BASE/"outputs").glob("*.png"))
        assert chat.image_data_uri(path).startswith("data:image/jpeg;base64,")
    elif task == "text-classification":
        out, stats = tools.run_generic("I love this film.", "", None, None)
        print(out, stats)
        assert out
    else:
        raise ValueError(task)

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        chat.CHATS_DIR = Path(d)/"chats"
        engine.BASE = Path(d)
        failed = []
        for name in local.list_local_models():
            try:
                check(name)
            except Exception:
                import traceback
                traceback.print_exc()
                failed.append(name)
            finally:
                engine.unload_model()
        assert not failed, failed
