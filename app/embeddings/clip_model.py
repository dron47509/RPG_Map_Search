"""CLIP embedding service using open_clip."""

from __future__ import annotations

from typing import Optional

import numpy as np
import open_clip
import torch
from PIL import Image

from app.config import settings


class ClipService:
    """Wrapper around open_clip to encode images and text to normalized vectors."""

    def __init__(
        self,
        model_name: str,
        pretrained: str,
        device: str = "cpu",
    ) -> None:
        self.device = device
        self.model_name = model_name
        self.pretrained = pretrained
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            model_name, pretrained=pretrained
        )
        self.model.eval()
        self.model.to(self.device)
        self.tokenizer = open_clip.get_tokenizer(model_name)

    def encode_image(self, image: Image.Image) -> np.ndarray:
        """Encode a PIL image into a normalized embedding."""
        with torch.no_grad():
            image_tensor = self.preprocess(image).unsqueeze(0).to(self.device)
            features: torch.Tensor = self.model.encode_image(image_tensor)
        return self._normalize(features)

    def encode_text(self, text: str) -> np.ndarray:
        """Encode a text prompt into a normalized embedding."""
        tokens = self.tokenizer([text])
        with torch.no_grad():
            features: torch.Tensor = self.model.encode_text(tokens.to(self.device))
        return self._normalize(features)

    @staticmethod
    def _normalize(tensor: torch.Tensor) -> np.ndarray:
        """L2-normalize and convert to numpy."""
        vec = tensor.cpu().numpy().astype("float32")
        norms = np.linalg.norm(vec, axis=1, keepdims=True) + 1e-10
        return (vec / norms)[0]


clip_service = ClipService(
    model_name=settings.CLIP_MODEL_NAME,
    pretrained=settings.CLIP_PRETRAINED,
    device=settings.CLIP_DEVICE,
)
