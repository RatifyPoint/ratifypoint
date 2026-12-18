"""CPU inference with the pinned, installed encoder. No remote model loader."""

import json
from collections.abc import Sequence
from importlib.util import find_spec
from pathlib import Path
from threading import Lock

import numpy as np
import onnxruntime as ort  # type: ignore[import-untyped]
from numpy.typing import NDArray
from tokenizers import Tokenizer

Vector = NDArray[np.float32]


class Encoder:
    def __init__(self) -> None:
        package = find_spec("ratifypoint_embeddings")
        if package is None or not package.origin:
            raise RuntimeError("Missing required ratifypoint-embeddings package")
        root = Path(package.origin).parent
        spec = json.loads((root / "encoder.json").read_text(encoding="utf-8"))
        self.query_prefix: str = spec["query"]
        self.passage_prefix: str = spec["passage"]
        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        # Indexing and interactive lookups share the session. Release the
        # large intermediate tensors of an indexing batch after inference.
        options.enable_cpu_mem_arena = False
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        model = next(k for k in spec["files"] if k.endswith(".onnx"))
        self.session = ort.InferenceSession(
            str(root / Path(model).name), options, providers=["CPUExecutionProvider"]
        )
        self.inputs = {node.name for node in self.session.get_inputs()}

    def encode(self, texts: Sequence[str], *, query: bool = False) -> Vector:
        prefix = self.query_prefix if query else self.passage_prefix
        encoded = [self.tokenizer.encode(prefix + t).ids for t in texts]
        shape = (len(encoded), max(map(len, encoded)))
        ids = np.zeros(shape, dtype=np.int64)
        mask = np.zeros_like(ids)
        for i, tokens in enumerate(encoded):
            ids[i, : len(tokens)] = tokens
            mask[i, : len(tokens)] = 1
        inputs = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            inputs["token_type_ids"] = np.zeros_like(ids)
        states = np.asarray(self.session.run(None, inputs)[0], dtype=np.float32)
        if states.ndim != 3 or states.shape[:2] != shape:
            raise ValueError(
                f"Encoder returned unexpected shape {states.shape} for inputs {shape}"
            )
        pooled: Vector = np.einsum("ijk,ij->ik", states, mask.astype(np.float32))
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        if not np.all(np.isfinite(norms) & (norms > 0)):
            raise ValueError("Encoder returned invalid vector norms")
        pooled /= norms
        return pooled


_model: Encoder | None = None
_loading = Lock()


def encoder() -> Encoder:
    """One immutable session shared by queries and indexing threads per process."""
    global _model
    with _loading:
        if _model is None:
            _model = Encoder()
        return _model
