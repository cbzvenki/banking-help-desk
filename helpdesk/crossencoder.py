"""Optional cross-encoder reranker (retrieval mode "hybrid_ce").

A cross-encoder reads the question and one guide together and gives a relevance score, so it can
weigh word order and meaning that the weighted feature reranker (title / body / bigram / dense /
fusion) cannot. The default model is ms-marco-MiniLM-L-6-v2 (22M parameters), run on the CPU.

Two ways to run it, tried in this order:
  1. sentence-transformers, if it is installed (pip install sentence-transformers)
  2. onnxruntime + tokenizers + huggingface_hub (pip install -r requirements-rerank.txt), which is much
     smaller than installing torch

The model is downloaded from Hugging Face on first use, or read from RERANK_MODEL_DIR (a folder with
tokenizer.json and model.onnx) when the machine has no internet. When none of this is available the
retriever falls back to the feature reranker and says so; the app never stops working because of it.
"""
from pathlib import Path

import numpy as np

# Hugging Face repositories that publish the same MiniLM cross-encoder as ONNX, tried in order
ONNX_SOURCES = (("cross-encoder/ms-marco-MiniLM-L6-v2", "onnx/model.onnx"),
                ("Xenova/ms-marco-MiniLM-L-6-v2", "onnx/model.onnx"))
MAX_LENGTH = 512


class CrossEncoderUnavailable(RuntimeError):
    pass


class CrossEncoderReranker:
    def __init__(self, settings):
        self.settings = settings
        self.model_name = settings.rerank_model
        self._backend = None
        self.error = None          # why the model could not be loaded (shown in the retrieval results)
        self.name = f"cross-encoder:{self.model_name.split('/')[-1]}"

    # ---- loading -----------------------------------------------------------------------------
    def load(self):
        """Load once. Returns True when the model is ready, False (with self.error set) otherwise."""
        if self._backend is not None:
            return True
        if self.error is not None:
            return False
        errors = []
        loaders = [self._load_local] if self.settings.rerank_model_dir else []
        loaders += [self._load_sentence_transformers, self._load_onnx_hub]
        for loader in loaders:
            try:
                self._backend = loader()
                return True
            except Exception as error:   # missing package, no network, wrong files: try the next way
                errors.append(f"{loader.__name__.removeprefix('_load_')}: {type(error).__name__}: {str(error)[:160]}")
        self.error = "; ".join(errors)
        return False

    @property
    def available(self):
        return self.load()

    def _load_sentence_transformers(self):
        from sentence_transformers import CrossEncoder

        model = CrossEncoder(self.model_name, max_length=MAX_LENGTH, device="cpu")
        return lambda pairs: np.asarray(model.predict(pairs, batch_size=32, show_progress_bar=False), dtype=np.float32).reshape(-1)

    def _load_local(self):
        folder = Path(self.settings.rerank_model_dir).expanduser()
        onnx = next((p for p in (folder / "model.onnx", folder / "onnx" / "model.onnx") if p.exists()), None)
        if onnx is None or not (folder / "tokenizer.json").exists():
            raise CrossEncoderUnavailable(f"{folder} needs tokenizer.json and model.onnx")
        return self._onnx(folder / "tokenizer.json", onnx)

    def _load_onnx_hub(self):
        from huggingface_hub import hf_hub_download

        repos = [(self.model_name, "onnx/model.onnx")] + [s for s in ONNX_SOURCES if s[0] != self.model_name]
        last = None
        for repo, file in repos:
            try:
                return self._onnx(hf_hub_download(repo, "tokenizer.json"), hf_hub_download(repo, file))
            except Exception as error:
                last = error
        raise last

    @staticmethod
    def _onnx(tokenizer_path, model_path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(str(tokenizer_path))
        tok.enable_truncation(MAX_LENGTH)
        tok.enable_padding()
        options = ort.SessionOptions()
        options.log_severity_level = 3
        session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        names = {i.name for i in session.get_inputs()}

        def predict(pairs):
            out = []
            for start in range(0, len(pairs), 32):
                enc = tok.encode_batch(pairs[start:start + 32])
                feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                        "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64)}
                if "token_type_ids" in names:
                    feed["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
                logits = session.run(None, {k: v for k, v in feed.items() if k in names})[0]
                out.append(np.asarray(logits, dtype=np.float32).reshape(len(enc), -1)[:, 0])
            return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)

        return predict

    # ---- scoring -----------------------------------------------------------------------------
    def score(self, query, passages):
        """One relevance score per passage (higher is more relevant). Raises if the model is unavailable."""
        if not self.load():
            raise CrossEncoderUnavailable(self.error)
        if not passages:
            return np.zeros(0, dtype=np.float32)
        return self._backend([(query, p) for p in passages])
