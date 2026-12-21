"""Antrenare LoRA, rulată ca proces separat: python -m hflab.lora_train <job.json>

Scrie progresul (o linie JSON pe pas) în <job>/progres.jsonl și adaptorul în <job>/adaptor/.
Separat de interfață: poate fi oprit oricând, iar memoria plăcii se eliberează la final."""
import json
import math
import random
import signal
import sys
import time
from pathlib import Path

STOP = {"now": False}

# întrebări obișnuite: modelul de bază le răspunde înainte de antrenare, iar răspunsurile lui intră în date,
# ca să-și păstreze comportamentul normal (altfel ar repeta peste tot ce a învățat)
GENERAL = [
    "Cât fac 12 ori 7?", "Scrie o propoziție despre toamnă.", "Care este capitala Franței?",
    "Explică pe scurt ce este fotosinteza.", "Dă-mi trei sfaturi pentru un somn mai bun.",
    "Tradu în engleză: «Mâine plouă la Brașov.»", "Scrie o funcție Python care inversează un șir.",
    "Care e diferența dintre RAM și SSD?", "Rezumă într-o frază povestea Scufiței Roșii.",
    "Ce este un număr prim? Dă două exemple.", "Recomandă o carte pentru un copil de 10 ani.",
    "Cum fierb un ou moale?", "What is 15% of 80?", "Write a haiku about the sea.",
    "Explain what an API is in one sentence.", "Name three planets in the solar system.",
    "Câte zile are un an bisect?", "Scrie un mesaj scurt de mulțumire pentru un coleg.",
    "Ce înseamnă «CPU»?", "List two benefits of regular exercise.",
]


# Verificarea de după antrenare: cunoștințe simple, cu răspuns ușor de recunoscut, NEFOLOSITE la antrenare.
CHECKS = [
    ("Cât fac 9 ori 8?", ["72"]),
    ("Who wrote Romeo and Juliet?", ["shakespeare"]),
    ("Care este capitala Italiei?", ["roma", "rome"]),
    ("Câte zile are o săptămână?", ["7 zile", "șapte zile", "sapte zile", "seven days"]),
    ("What color is the sky on a clear day?", ["blue"]),
]


def health_check(model, tok, dev, unsloth=False):
    """Aceleași întrebări cu adaptorul oprit (înainte) și pornit (după). „Uitat” = baza știa, modelul antrenat nu."""
    model.eval()
    if unsloth:
        from unsloth import FastLanguageModel
        FastLanguageModel.for_inference(model)
    rows = []
    for q, keys in CHECKS:
        msgs = [{"role": "user", "content": q}]
        with model.disable_adapter():
            before = generate(model, tok, msgs, dev, 80)
        after = generate(model, tok, msgs, dev, 80)
        ok_b, ok_a = (any(k in x.lower() for k in keys) for x in (before, after))
        rows.append({"q": q, "before": before, "after": after, "knew": ok_b, "knows": ok_a})
    return rows


def check_summary(rows):
    known = [r for r in rows if r["knew"]]
    forgot = [r for r in known if not r["knows"]]
    if not known:
        return "🩺 Verificare: modelul de bază nu a știut întrebările de control, nu pot compara."
    if not forgot:
        return f"🩺 Verificare: a păstrat cunoștințele generale ({len(known)}/{len(known)} răspunsuri corecte)."
    qs = "; ".join(f"„{r['q']}” → _{r['after'][:70].strip()}_" for r in forgot[:3])
    return (f"⚠️ **A uitat {len(forgot)} din {len(known)} cunoștințe generale**: {qs}. "
            "Încearcă „Ușor”, mai puține epoci sau date mai variate (bifează „Păstrează comportamentul normal”).")


def generate(model, tok, msgs, dev, max_new=200):
    import torch
    ids = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(dev)
    with torch.no_grad():
        out = model.generate(**ids, max_new_tokens=max_new, do_sample=False, pad_token_id=tok.pad_token_id)
    return tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True).strip()


def general_examples(model, tok, dev, base, n, job):
    """Răspunsurile modelului de bază la întrebări obișnuite (păstrate pe disc pentru reutilizare)."""
    cache = Path(job).parent / "_obisnuite" / (Path(base).name + ".jsonl")
    have = {}
    if cache.exists():
        for line in cache.read_text().splitlines():
            m = json.loads(line)["messages"]
            have[m[0]["content"]] = m
    model.eval()
    for i, q in enumerate(GENERAL[:n]):
        if q not in have and not STOP["now"]:
            log(Path(job), phase="general", msg=f"Pregătesc exemple obișnuite ({i + 1}/{n})…")
            have[q] = [{"role": "user", "content": q},
                       {"role": "assistant", "content": generate(model, tok, [{"role": "user", "content": q}], dev)}]
    cache.parent.mkdir(exist_ok=True)
    cache.write_text("".join(json.dumps({"messages": m}, ensure_ascii=False) + "\n" for m in have.values()))
    return [have[q] for q in GENERAL[:n] if q in have and have[q][-1]["content"]]


def log(job, **kv):
    kv["t"] = round(time.time(), 1)
    with open(job / "progres.jsonl", "a") as f:
        f.write(json.dumps(kv, ensure_ascii=False) + "\n")


def load_examples(paths):
    out = []
    for p in paths:
        for line in Path(p).read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ex = json.loads(line)
            except ValueError:
                continue
            msgs = ex.get("messages")
            if msgs and msgs[-1].get("role") == "assistant" and msgs[-1].get("content"):
                out.append(msgs)
    return out


def encode(tok, msgs, max_len):
    """input_ids + labels: învață doar replica finală a asistentului (restul = -100)."""
    prompt = tok.apply_chat_template(msgs[:-1], add_generation_prompt=True, tokenize=False)
    full = tok.apply_chat_template(msgs, tokenize=False)
    if not full.startswith(prompt):  # șablon care rescrie istoricul: învățăm tot textul
        prompt = ""
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"] if prompt else []
    f_ids = tok(full, add_special_tokens=False)["input_ids"]
    if len(f_ids) > max_len:  # păstrăm finalul (răspunsul) și tăiem din context
        cut = len(f_ids) - max_len
        f_ids, p_ids = f_ids[cut:], p_ids[cut:] if len(p_ids) > cut else []
    labels = [-100] * len(p_ids) + f_ids[len(p_ids):]
    return f_ids, labels


def main(job):
    job = Path(job)
    cfg = json.loads((job / "job.json").read_text())
    signal.signal(signal.SIGTERM, lambda *_: STOP.update(now=True))
    log(job, phase="start", msg="Pornesc…")
    unsloth = cfg.get("engine") == "unsloth"
    if unsloth:  # trebuie importat înaintea lui transformers/peft (le modifică pentru viteză)
        from unsloth import FastLanguageModel
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    random.seed(cfg.get("seed", 42))
    torch.manual_seed(cfg.get("seed", 42))
    cuda = torch.cuda.is_available() and cfg.get("device", "auto") != "cpu"
    dev = "cuda" if cuda else "cpu"
    cc = torch.cuda.get_device_capability(0) if cuda else (0, 0)
    dtype = torch.bfloat16 if cuda and cc[0] >= 8 else torch.float32  # Pascal (P5000): fp32

    if unsloth:
        q4 = bool(cfg.get("load_4bit", True))
        log(job, phase="load", msg=f"Încarc modelul de bază cu Unsloth ({'4 biți' if q4 else '16 biți'})…")
        model, tok = FastLanguageModel.from_pretrained(model_name=cfg["base"], max_seq_length=int(cfg["max_len"]),
                                                       dtype=None, load_in_4bit=q4)
        tok = getattr(tok, "tokenizer", tok)  # unele modele vin cu „processor”
        FastLanguageModel.for_inference(model)
    else:
        log(job, phase="load", msg=f"Încarc modelul de bază ({'placa video' if cuda else 'procesor'}, {str(dtype)[6:]})…")
        tok = AutoTokenizer.from_pretrained(cfg["base"])
        model = AutoModelForCausalLM.from_pretrained(cfg["base"], dtype=dtype).to(dev)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    examples = load_examples(cfg["data"])
    n_general = 0
    if cfg.get("general", True) and examples:
        n_general = min(len(GENERAL), max(6, len(examples) // 4))
        general = general_examples(model, tok, dev, cfg["base"], n_general, job)
        n_general = len(general)
    if unsloth:
        FastLanguageModel.for_training(model)
        model = FastLanguageModel.get_peft_model(
            model, r=int(cfg["rank"]), lora_alpha=int(cfg["rank"]) * 2, lora_dropout=0, bias="none",
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
            use_gradient_checkpointing="unsloth", random_state=cfg.get("seed", 42), max_seq_length=int(cfg["max_len"]))
    else:
        model.config.use_cache = False
        if cfg.get("checkpointing", True):
            model.gradient_checkpointing_enable()
            model.enable_input_require_grads()
        lcfg = LoraConfig(r=int(cfg["rank"]), lora_alpha=int(cfg["rank"]) * 2, lora_dropout=0.05, bias="none",
                          task_type="CAUSAL_LM", target_modules=cfg.get("targets") or "all-linear")
        model = get_peft_model(model, lcfg)
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())

    data = [encode(tok, m, int(cfg["max_len"])) for m in examples]
    data = [d for d in data if any(x != -100 for x in d[1])]
    if not data:
        log(job, phase="error", msg="Nu am găsit exemple bune (format „messages” cu replica asistentului la final).")
        return 2
    random.shuffle(data)
    n_val = max(1, len(data) // 10) if len(data) >= 10 else 0
    val, train = data[:n_val], data[n_val:]
    if n_general:  # nu intră la verificare: verificarea măsoară doar ce vrei să învețe
        train += [d for d in (encode(tok, m, int(cfg["max_len"])) for m in general) if any(x != -100 for x in d[1])]
    bs, accum, epochs = int(cfg["batch"]), int(cfg["accum"]), float(cfg["epochs"])
    steps_per_epoch = math.ceil(len(train) / (bs * accum))
    total_steps = max(1, int(round(steps_per_epoch * epochs)))
    log(job, phase="ready", engine="Unsloth" if unsloth else "Standard", examples=len(train), val=len(val), steps=total_steps, trainable=trainable, total=total,
        msg=("⚡ Unsloth · " if unsloth else "") + f"{len(train)} exemple de antrenare" + (f" (din care {n_general} obișnuite)" if n_general else "")
            + f", {len(val)} de verificare · {trainable / 1e6:.1f} M parametri antrenați "
            f"din {total / 1e6:.0f} M ({100 * trainable / total:.2f}%)")

    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=float(cfg["lr"]), weight_decay=0.0)
    warm = max(1, total_steps // 10)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, total_steps - warm))))

    def batch(items):
        n = max(len(x[0]) for x in items)
        ids = torch.full((len(items), n), tok.pad_token_id)
        lab = torch.full((len(items), n), -100)
        att = torch.zeros((len(items), n), dtype=torch.long)
        for i, (a, b) in enumerate(items):
            ids[i, :len(a)], lab[i, :len(b)], att[i, :len(a)] = torch.tensor(a), torch.tensor(b), 1
        return ids.to(dev), lab.to(dev), att.to(dev)

    def evaluate():
        if not val:
            return None
        model.eval()
        tot = 0.0
        with torch.no_grad():
            for i in range(0, len(val), bs):
                ids, lab, att = batch(val[i:i + bs])
                tot += model(input_ids=ids, attention_mask=att, labels=lab).loss.item()
        model.train()
        return tot / math.ceil(len(val) / bs)

    model.train()
    step, t0, order = 0, time.time(), []
    val0 = evaluate()
    if val0 is not None:
        log(job, phase="eval", step=0, val_loss=round(val0, 4))
    while step < total_steps and not STOP["now"]:
        if len(order) < bs * accum:
            order += random.sample(train, len(train))
        run = 0.0
        for _ in range(accum):
            chunk, order = order[:bs], order[bs:]
            ids, lab, att = batch(chunk)
            loss = model(input_ids=ids, attention_mask=att, labels=lab).loss / accum
            loss.backward()
            run += loss.item()
        torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
        opt.step()
        sched.step()
        opt.zero_grad(set_to_none=True)
        step += 1
        el = time.time() - t0
        rec = {"phase": "train", "step": step, "steps": total_steps, "loss": round(run, 4),
               "lr": sched.get_last_lr()[0], "eta": round(el / step * (total_steps - step))}
        if cuda:
            rec["vram"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
        if step % max(1, steps_per_epoch) == 0 or step == total_steps:
            v = evaluate()
            if v is not None:
                rec["val_loss"] = round(v, 4)
        log(job, **rec)

    out = job / "adaptor"
    model.save_pretrained(out)
    tok.save_pretrained(out)
    stopped = STOP["now"]
    took = round(time.time() - t0)
    check = ""
    if cfg.get("check", True) and not stopped:
        log(job, phase="check", msg="🩺 Verific dacă modelul a păstrat cunoștințele generale…")
        try:
            if unsloth:  # pe 4 biți baza răspunde mai slab: verific forma finală (16 biți + adaptor), ca la „Topește”
                del model, opt
                import gc
                gc.collect()
                torch.cuda.empty_cache()
                from peft import PeftModel
                full = torch.bfloat16 if cuda and cc[0] >= 8 else torch.float32
                model = AutoModelForCausalLM.from_pretrained(cfg["base"], dtype=full).to(dev)
                model = PeftModel.from_pretrained(model, out).to(dev)
            rows = health_check(model, tok, dev)
            (job / "verificare.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
            check = check_summary(rows)
        except Exception as e:  # verificarea nu are voie să strice o antrenare reușită
            check = f"🩺 Verificarea nu a mers: {e}"
    log(job, phase="done", stopped=stopped, step=step, check=check,
        msg=("⏹ Oprit" if stopped else "✅ Gata") + f" după {step} pași, în {took} s. Adaptorul e salvat."
            + (f"  \n{check}" if check else ""))
    return 0


def merge(job, out_dir):
    """Topește adaptorul în modelul de bază → model Transformers complet (pe procesor, fără placa video)."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer
    job, out_dir = Path(job), Path(out_dir)
    cfg = json.loads((job / "job.json").read_text())
    src = json.loads((Path(cfg["base"]) / "config.json").read_text()).get("torch_dtype") or "bfloat16"
    dt = getattr(torch, src, torch.bfloat16)
    # în tipul original (bf16): un model 7B cere ~15 GB RAM, nu 30 ca în fp32
    model = AutoModelForCausalLM.from_pretrained(cfg["base"], dtype=dt, low_cpu_mem_usage=True)
    model = PeftModel.from_pretrained(model, job / "adaptor").merge_and_unload()
    model.save_pretrained(out_dir, safe_serialization=True)
    AutoTokenizer.from_pretrained(job / "adaptor").save_pretrained(out_dir)
    for extra in ("generation_config.json", "chat_template.jinja"):
        if (Path(cfg["base"]) / extra).exists() and not (out_dir / extra).exists():
            (out_dir / extra).write_bytes((Path(cfg["base"]) / extra).read_bytes())
    (out_dir / "HFLAB_LORA.json").write_text(json.dumps({"base": cfg["base"], "job": str(job), "name": cfg["name"]},
                                                         ensure_ascii=False, indent=1))
    return 0


def compare(job):
    """Înainte / după: aceleași întrebări, cu adaptorul oprit și pornit."""
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer
    job = Path(job)
    cfg = json.loads((job / "job.json").read_text())
    qs = json.loads((job / "intrebari.json").read_text())
    cuda = torch.cuda.is_available()
    dev = "cuda" if cuda else "cpu"
    dtype = torch.bfloat16 if cuda and torch.cuda.get_device_capability(0)[0] >= 8 else torch.float32
    tok = AutoTokenizer.from_pretrained(job / "adaptor")
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(cfg["base"], dtype=dtype).to(dev)
    model = PeftModel.from_pretrained(model, job / "adaptor").to(dev).eval()
    rows = []
    for q in qs:
        msgs = [{"role": "user", "content": q}]
        with model.disable_adapter():
            before = generate(model, tok, msgs, dev, 160)
        rows.append({"q": q, "before": before, "after": generate(model, tok, msgs, dev, 160)})
    (job / "comparatie.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__" and sys.argv[1] == "compare":
    sys.exit(compare(sys.argv[2]))
elif __name__ == "__main__" and sys.argv[1] == "merge":
    sys.exit(merge(sys.argv[2], sys.argv[3]))
elif __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1]))
    except Exception as e:  # mesajul ajunge în interfață
        import traceback
        log(Path(sys.argv[1]), phase="error", msg=f"{type(e).__name__}: {e}"[:600], trace=traceback.format_exc()[-3000:])
        sys.exit(1)
