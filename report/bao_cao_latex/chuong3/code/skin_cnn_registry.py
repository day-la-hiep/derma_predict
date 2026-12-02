    SKIN_CNN_MODEL_DIR: str = str(
        _REPO_ROOT / "ml" / "model" / "model_output"
    )
    SKIN_CNN_DEFAULT_MODEL: str = "efficientnet-b0"
    SKIN_CNN_MODELS: dict[str, str] = {
        "resnet18-baseline": "ResNet18_Baseline_best.pth",
        "resnet18-amkc": "ResNet18_AMKC_best.pth",
        "resnet50": "ResNet50_best.pth",
        "efficientnet-b0": "EfficientNetB0_best.pth",
        "densenet121": "DenseNet121_best.pth",
    }

# ...

_predictors: dict[str, SkinCNNPredictor] = {}
_lock = threading.Lock()


def get_predictor(model_id: str | None = None) -> SkinCNNPredictor:
    model_id = model_id or settings.SKIN_CNN_DEFAULT_MODEL
    if model_id not in settings.SKIN_CNN_MODELS:
        raise ValueError(f"model CNN không hợp lệ: {model_id}")
    with _lock:
        predictor = _predictors.get(model_id)
        if predictor is None:
            path = Path(settings.SKIN_CNN_MODEL_DIR) / settings.SKIN_CNN_MODELS[model_id]
            logger.info("load checkpoint CNN: id=%s file=%s", model_id, path.name)
            predictor = SkinCNNPredictor(str(path))
            logger.info("loaded CNN model: %s (%d classes)", predictor.model_name, predictor.num_classes)
            _predictors[model_id] = predictor
        return predictor
