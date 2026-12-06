"""Embeddings: multilingual-e5-small through ONNX Runtime (clodia-platform#769).

Mean pooling over the attention mask, L2 normalisation, at most 512 tokens.
e5 wants a prefix: `passage: ` for what is stored (chunks, routing profile
pieces), `query: ` for what is searched (queries, messages). One inference at
a time; the session is loaded on first use.
"""
from __future__ import annotations

import threading

from . import model

ROLES = {"passage": "passage: ", "query": "query: "}
MAX_TOKENS = 512
BATCH = 32


class ModelNotReady(RuntimeError):
    """The model is not downloaded (yet): RAG verbs answer 502, routing 503."""


_lock = threading.Lock()
_loaded: dict = {}


def _load():
    key = str(model.model_dir())
    if _loaded.get("key") == key:
        return _loaded["session"], _loaded["tokenizer"]
    if not model.ready():
        raise ModelNotReady(f"RAG integrato: modello non pronto ({model.state()})")
    import onnxruntime as ort
    from tokenizers import Tokenizer
    d = model.model_dir()
    tok = Tokenizer.from_file(str(d / "tokenizer.json"))
    tok.enable_truncation(MAX_TOKENS)
    pad = tok.token_to_id("<pad>")
    tok.enable_padding(pad_id=1 if pad is None else pad, pad_token="<pad>")
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    session = ort.InferenceSession(str(d / "model.onnx"), sess_options=opts,
                                   providers=["CPUExecutionProvider"])
    _loaded.update(key=key, session=session, tokenizer=tok,
                   inputs={i.name for i in session.get_inputs()})
    return session, tok


def encode(texts: list[str], role: str = "passage"):
    """`texts` → float32 array (n, 384), each row of unit norm."""
    import numpy as np
    if role not in ROLES:
        raise ValueError(f"role: {', '.join(ROLES)}")
    prefix = ROLES[role]
    out = []
    with _lock:
        session, tok = _load()
        names = _loaded["inputs"]
        for i in range(0, len(texts), BATCH):
            enc = tok.encode_batch([prefix + t for t in texts[i:i + BATCH]])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in names:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = session.run(None, feed)[0]
            m = mask[..., None].astype(np.float32)
            pooled = (hidden * m).sum(axis=1) / np.clip(m.sum(axis=1), 1e-9, None)
            pooled /= np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12, None)
            out.append(pooled.astype(np.float32))
    return np.concatenate(out) if out else np.zeros((0, model.DIM), dtype=np.float32)


def encode_one(text: str, role: str = "query"):
    return encode([text], role)[0]
