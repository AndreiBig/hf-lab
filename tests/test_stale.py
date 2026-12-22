"""O pagină rămasă de la altă versiune nu are voie să pornească funcții (numerele lor s-au mutat)."""
import gradio as gr
import httpx
import pytest

from hflab import stale


def lab(extra=False):
    with gr.Blocks() as demo:
        table, text, out = gr.Dataframe(), gr.Textbox(), gr.Textbox()
        if extra:
            gr.Button("nou").click(lambda: "nou", None, out)
        gr.Button("Adaugă").click(lambda t: "adăugat", text, out)
        gr.Button("Salvează").click(lambda t: "salvat", table, out)
    return demo


def test_signature_follows_the_layout():
    assert stale.signature(lab()) != stale.signature(lab(extra=True))


@pytest.fixture(scope="module")
def server():
    demo = lab().queue()
    script, kwargs = stale.protect(demo)
    _, url, _ = demo.launch(prevent_thread_lock=True, quiet=True, app_kwargs=kwargs, head=script)
    yield url, stale.signature(demo)
    demo.close()


def test_only_the_current_page_may_call(server):
    url, current = server

    def join(**headers):
        body = {"data": ["x"], "fn_index": 0, "session_hash": "proba"}
        return httpx.post(url + "gradio_api/queue/join", json=body, headers=headers)

    assert join(**{stale.HEADER: current}).status_code == 200
    assert join().status_code == 200  # programe, fără browser
    old = join(**{stale.HEADER: "versiune-veche"})
    assert old.status_code == 409 and "Reîncarcă" in old.json()["detail"] and stale.HEADER in old.headers
    assert join(**{"sec-fetch-site": "same-origin"}).status_code == 409  # pagină dinainte de verificare
    assert current in httpx.get(url).text
