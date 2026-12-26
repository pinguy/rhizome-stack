"""Offline CPU scene/object features, not a biometric or identity classifier."""
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from torchvision.models import SqueezeNet1_1_Weights, squeezenet1_1

from store import digest

CHECKSUM = "b8a52dc049b60e4b6ab68ad0df457362afab8b6304b2febdc1650a5dab4d7e7b"


@dataclass
class Frame:
    id: str
    space: str
    observed: str
    inferred: str
    vector: np.ndarray


class Encoder:
    def __init__(self, weights):
        blob = Path(weights).read_bytes()
        if digest(blob) != CHECKSUM:
            raise ValueError("unexpected SqueezeNet 1.1 weights")
        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.model = squeezenet1_1().eval()
        self.model.load_state_dict(torch.load(io.BytesIO(blob), weights_only=True, map_location="cpu"))
        spec = SqueezeNet1_1_Weights.IMAGENET1K_V1
        self.transform = spec.transforms()
        self.categories = spec.meta["categories"]

    @torch.inference_mode()
    def encode(self, path):
        with Path(path).open("rb") as stream:
            blob = stream.read(16 * 1024 * 1024 + 1)
        if len(blob) > 16 * 1024 * 1024:
            raise ValueError("encoded image exceeds 16 MiB")
        with Image.open(io.BytesIO(blob), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 20_000_000:
                raise ValueError("image exceeds 20 MP")
            image = ImageOps.exif_transpose(source).convert("RGB")
            observed = f"{image.width} x {image.height} pixels; source mode {source.mode}"
        features = self.model.features(self.transform(image).unsqueeze(0))
        vector = torch.nn.functional.normalize(features.mean(dim=(2, 3)))[0].numpy()
        scores = self.model.classifier(features).flatten()
        inferred = ", ".join(self.categories[i] for i in scores.topk(3).indices.tolist())
        return Frame(digest(blob), "squeezenet1_1:" + CHECKSUM + ":avgpool-v1", observed, inferred, vector)
