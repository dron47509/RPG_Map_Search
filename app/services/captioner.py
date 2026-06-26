"""Local image captioning using BLIP."""

from __future__ import annotations

import torch
from PIL import Image
from transformers import BlipForConditionalGeneration, BlipProcessor


def _get_default_device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


class BlipCaptioner:
    """Generate captions for images using BLIP."""

    def __init__(self, device: str = "cpu") -> None:
        self.device = device
        self.processor = BlipProcessor.from_pretrained(
            "Salesforce/blip-image-captioning-base"
        )
        self.model = BlipForConditionalGeneration.from_pretrained(
            "Salesforce/blip-image-captioning-base"
        ).to(self.device)

    @torch.no_grad()
    def caption(self, img: Image.Image, max_new_tokens: int = 40) -> str:
        inputs = self.processor(images=img, return_tensors="pt").to(self.device)
        output_ids = self.model.generate(**inputs, max_new_tokens=max_new_tokens)
        text = self.processor.decode(output_ids[0], skip_special_tokens=True)
        return text.strip()


captioner = BlipCaptioner(device=_get_default_device())

