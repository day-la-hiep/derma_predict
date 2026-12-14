# Kiến trúc chép từ ai_service/app/tools/skin_image/classifier.py (khớp notebook lúc train) để folder này chạy độc lập.

from typing import Any, cast

import torch
import torch.nn as nn
from PIL import Image
from torchvision import models, transforms  # pyright: ignore[reportMissingTypeStubs]

IMG_SIZE = 224
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


class AdaptiveMultiKernelConv(nn.Module):
    def __init__(self, lambda_scale: float = 0.10, kernels: list[int] | None = None):
        super().__init__()
        self.kernels = kernels or [3, 5]
        self.lambda_scale = lambda_scale
        self.convs = nn.ModuleDict()
        self.gates = nn.ParameterDict()
        for k in self.kernels:
            self.convs[f"conv{k}"] = nn.Conv2d(3, 3, kernel_size=k, padding=k // 2, bias=False)
            self.gates[f"gate{k}"] = nn.Parameter(torch.ones(1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = torch.zeros_like(x)
        for k in self.kernels:
            residual = residual + torch.tanh(self.gates[f"gate{k}"]) * self.convs[f"conv{k}"](x)
        return x + self.lambda_scale * residual


def standard_head(feat_dim: int, num_classes: int, hidden: int = 512, dropout: float = 0.4) -> nn.Sequential:
    return nn.Sequential(
        nn.BatchNorm1d(feat_dim),
        nn.Dropout(dropout),
        nn.Linear(feat_dim, hidden),
        nn.ReLU(inplace=True),
        nn.BatchNorm1d(hidden),
        nn.Dropout(dropout * 0.5),
        nn.Linear(hidden, num_classes),
    )


class ResNet18Variant(nn.Module):
    def __init__(self, num_classes: int, use_amkc: bool, lambda_scale: float = 0.10, kernels: list[int] | None = None):
        super().__init__()
        if use_amkc:
            self.amkc = AdaptiveMultiKernelConv(lambda_scale, kernels)
        backbone = models.resnet18(weights=None)
        self.stem = nn.Sequential(backbone.conv1, backbone.bn1, backbone.relu, backbone.maxpool)
        self.layer1 = backbone.layer1
        self.layer2 = backbone.layer2
        self.layer3 = backbone.layer3
        self.layer4 = backbone.layer4
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.head = standard_head(backbone.fc.in_features, num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if hasattr(self, "amkc"):
            x = self.amkc(x)
        x = self.stem(x)
        x = self.layer4(self.layer3(self.layer2(self.layer1(x))))
        return self.head(self.pool(x).flatten(1))


def build_model(model_name: str, num_classes: int, config: dict[str, Any]) -> nn.Module:
    if model_name == "ResNet-18 Baseline":
        return ResNet18Variant(num_classes, use_amkc=False)
    if model_name == "ResNet-18 + AMKC":
        return ResNet18Variant(
            num_classes,
            use_amkc=True,
            lambda_scale=config.get("lambda_scale", 0.10),
            kernels=config.get("amkc_kernels", [3, 5]),
        )
    if model_name == "ResNet-50":
        model = models.resnet50(weights=None)
        model.fc = standard_head(model.fc.in_features, num_classes)  # pyright: ignore[reportAttributeAccessIssue]
        return model
    if model_name == "EfficientNet-B0":
        model = models.efficientnet_b0(weights=None)
        model.classifier = standard_head(model.classifier[1].in_features, num_classes)  # pyright: ignore[reportArgumentType]
        return model
    if model_name == "DenseNet-121":
        model = models.densenet121(weights=None)
        model.classifier = standard_head(model.classifier.in_features, num_classes)  # pyright: ignore[reportAttributeAccessIssue]
        return model
    raise ValueError(f"Kiến trúc CNN không hỗ trợ: {model_name}")


class SkinCNNPredictor:
    def __init__(self, checkpoint_path: str):
        checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
        self.model_name: str = checkpoint["model_name"]
        self.class_names: list[str] = checkpoint["class_names"]
        self.num_classes: int = checkpoint.get("num_classes", len(self.class_names))
        self.config: dict[str, Any] = checkpoint.get("architecture_config", {}) or {}
        self.best_val_acc = checkpoint.get("best_val_acc")
        self.model = build_model(self.model_name, self.num_classes, self.config)
        self.model.load_state_dict(checkpoint["model_state_dict"], strict=True)
        self.model.eval()

        norm = checkpoint.get("normalization", {"mean": IMAGENET_MEAN, "std": IMAGENET_STD})
        self.image_size: int = checkpoint.get("image_size", IMG_SIZE)
        self.transform = transforms.Compose([
            transforms.Resize((self.image_size, self.image_size)),
            transforms.ToTensor(),
            transforms.Normalize(norm["mean"], norm["std"]),
        ])

    @torch.no_grad()
    def predict(self, image: Image.Image) -> list[tuple[str, float]]:
        x = cast(torch.Tensor, self.transform(image.convert("RGB"))).unsqueeze(0)
        probabilities = torch.softmax(self.model(x), dim=1)[0].tolist()
        ranked = sorted(zip(self.class_names, probabilities), key=lambda item: item[1], reverse=True)
        return ranked
