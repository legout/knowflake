"""The one supported local embedding recipe: multilingual E5-small, supplied by the user, never fetched."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from .common import KnowflakeError

DIMENSIONS = 384
MAX_TOKENS = 192  # Including both special tokens.
TOKENIZER, WEIGHTS = "tokenizer.json", "onnx/model_qint8_avx512_vnni.onnx"
SHA256 = {TOKENIZER: "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
          WEIGHTS: "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"}
# An index records this whole; vectors of another recipe are not comparable.
RECIPE = {"model": "intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3",
          "model_sha256": SHA256[WEIGHTS], "tokenizer_sha256": SHA256[TOKENIZER],
          "preprocessing": 1}  # Raise when prefixes, joining, truncation, pooling or normalization change.


def _verified(directory: Path, name: str) -> bytes:
    """Exactly the bytes that were hashed are used, not the file read again."""
    try:
        data = (directory / name).read_bytes()
    except OSError as exc:
        raise KnowflakeError("model_unavailable",
                             f"the local model has no readable {name} ({type(exc).__name__})") from None
    if hashlib.sha256(data).hexdigest() != SHA256[name]:
        raise KnowflakeError("model_mismatch", f"{name} is not the supported {RECIPE['model']} file")
    return data


def model_files(directory: str | Path) -> tuple[bytes, bytes]:
    """The verified tokenizer and weights, neither parsed nor loaded."""
    return _verified(Path(directory), TOKENIZER), _verified(Path(directory), WEIGHTS)


class LocalE5:
    """Encodes one text at a time: quantized inference depends on the batch, so only this gives
    equal texts equal vectors."""

    def __init__(self, directory: str | Path):
        tokenizer, weights = model_files(directory)
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")  # importing onnxruntime would try the network
        try:
            import numpy
            import onnxruntime
            from tokenizers import Tokenizer
        except ImportError:
            raise KnowflakeError("model_unavailable", "hybrid search needs the optional packages of "
                                 "knowflake[sqlite-hybrid] or knowflake[lancedb-hybrid]") from None
        self._numpy = numpy
        try:
            self._tokenizer = Tokenizer.from_str(tokenizer.decode("utf-8"))
            self._tokenizer.enable_truncation(max_length=MAX_TOKENS)
            self._tokenizer.no_padding()
            self._session = onnxruntime.InferenceSession(weights, providers=["CPUExecutionProvider"])
        except Exception as exc:  # Both native libraries raise their own direct Exception subclasses.
            raise KnowflakeError("model_unavailable",
                                 f"the local model could not be loaded ({type(exc).__name__})") from None
        self._inputs = {item.name for item in self._session.get_inputs()}

    def query(self, text: str) -> bytes:
        return self._encode("query: " + text)

    def passage(self, heading: str, body: str) -> bytes:
        return self._encode("passage: " + "\n".join(filter(None, (heading, body))))

    def _encode(self, text: str) -> bytes:
        """Masked mean over the tokens, L2-normalized, as raw float32."""
        np = self._numpy
        encoded = self._tokenizer.encode(text)
        mask = np.asarray([encoded.attention_mask], dtype=np.int64)
        feed = {"input_ids": np.asarray([encoded.ids], dtype=np.int64), "attention_mask": mask}
        if "token_type_ids" in self._inputs:
            feed["token_type_ids"] = np.zeros_like(mask)
        try:
            hidden: Any = self._session.run(None, feed)[0]
        except Exception as exc:
            raise KnowflakeError("model_unavailable", f"local inference failed ({type(exc).__name__})") from None
        vector = ((hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1)[:, None])[0].astype(np.float32)
        vector /= np.linalg.norm(vector)
        if vector.shape != (DIMENSIONS,) or not np.isfinite(vector).all():
            raise KnowflakeError("model_unavailable", "the local model returned an unusable vector")
        return vector.tobytes()
